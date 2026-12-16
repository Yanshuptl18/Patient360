"""Asynchronous document ingestion job orchestration with persistent state, leases, and retries."""

import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.audit.service import log_audit_event
from backend.core.config import settings
from backend.core.database import SessionLocal
from backend.core.exceptions import AuthorizationError, EntityNotFoundError
from backend.documents.service import ensure_document_write_access, get_document
from backend.documents.storage import DocumentStorageBackend, get_storage
from backend.ingestion.service import ingest_document
from backend.models.document import Document
from backend.models.job import IngestionJob
from backend.models.user import User
from backend.patients.service import check_user_patient_access

logger = logging.getLogger(__name__)

# Bounded thread pool for asynchronous background ingestion workers
_job_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ingestion-worker")

_ACTIVE_STATUSES = ("queued", "processing")


def _require_write_access(db: Session, user: User, document: Document) -> None:
    """Rejects callers without write scope on the document."""
    ensure_document_write_access(db, user, document)


def _active_job_for_document(db: Session, document_id: str) -> IngestionJob | None:
    return (
        db.query(IngestionJob)
        .filter(
            IngestionJob.document_id == document_id,
            IngestionJob.status.in_(_ACTIVE_STATUSES),
        )
        .order_by(IngestionJob.created_at.desc())
        .first()
    )


def recover_stale_jobs(
    db: Session,
    document_id: str | None = None,
    include_all_active: bool = False,
) -> int:
    """
    Marks interrupted queued/processing jobs as failed.

    Processing jobs are considered live while their renewable lease is valid, so a second worker
    (or a second application instance) cannot steal a job that is still running. Legacy rows with
    no lease, and queued jobs, fall back to ``INGESTION_JOB_STALE_SECONDS`` based on ``updated_at``.

    ``include_all_active=True`` is an explicit single-instance maintenance mode: every active job
    is treated as orphaned. It is intentionally not used automatically on startup because a
    horizontally scaled deployment must not fail a sibling instance's live jobs.

    Jobs are not re-executed automatically: an operator can inspect the failure and use the retry
    or recover endpoints.
    """
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=settings.INGESTION_JOB_STALE_SECONDS)
    query = db.query(IngestionJob).filter(IngestionJob.status.in_(_ACTIVE_STATUSES))
    if not include_all_active:
        query = query.filter(
            or_(
                and_(
                    IngestionJob.status == "processing",
                    IngestionJob.lease_expires_at.is_(None),
                    IngestionJob.updated_at < cutoff,
                ),
                and_(
                    IngestionJob.status == "processing",
                    IngestionJob.lease_expires_at.is_not(None),
                    IngestionJob.lease_expires_at < now,
                ),
                and_(
                    IngestionJob.status == "queued",
                    IngestionJob.updated_at < cutoff,
                ),
            )
        )
    if document_id is not None:
        query = query.filter(IngestionJob.document_id == document_id)

    stale_jobs = query.all()
    if not stale_jobs:
        return 0

    recovered_document_ids = {job.document_id for job in stale_jobs}
    for job in stale_jobs:
        job.status = "failed"
        job.error_message = (
            "Ingestion job was interrupted before completion (worker crash or expired lease). "
            "Retry the job or recover the document."
        )
        job.updated_at = now
        job.active_document_id = None
        job.lease_owner = None
        job.lease_expires_at = None

    # Only fail the document when no other live job still owns it.
    db.flush()
    still_active_ids = {
        row[0]
        for row in db.query(IngestionJob.document_id)
        .filter(
            IngestionJob.document_id.in_(recovered_document_ids),
            IngestionJob.status.in_(_ACTIVE_STATUSES),
        )
        .all()
    }
    stuck_document_ids = recovered_document_ids - still_active_ids
    if stuck_document_ids:
        stuck_documents = (
            db.query(Document)
            .filter(
                Document.id.in_(stuck_document_ids),
                Document.ingestion_status.in_(["processing", "indexing"]),
            )
            .all()
        )
        for doc in stuck_documents:
            doc.ingestion_status = "failed"
            doc.error_message = (
                "Ingestion was interrupted before completion. Retry the ingestion job or recover "
                "the document."
            )

    db.commit()
    logger.warning("Recovered %d stale ingestion job(s) during reconciliation.", len(stale_jobs))
    return len(stale_jobs)


def _dispatch_job(
    db: Session,
    job: IngestionJob,
    document_id: str,
    user_id: str,
) -> None:
    """Submits a committed job to the in-process executor, failing it if dispatch is rejected."""
    try:
        _job_executor.submit(_execute_background_job, job.id, document_id, user_id)
    except RuntimeError:
        job.status = "failed"
        job.error_message = "Background ingestion executor is unavailable."
        job.updated_at = datetime.now(UTC)
        job.active_document_id = None
        job.lease_owner = None
        job.lease_expires_at = None
        db.commit()
        logger.error("Could not dispatch ingestion job %s; executor rejected the task.", job.id)


def enqueue_ingestion_job(
    db: Session,
    storage: DocumentStorageBackend,
    document_id: str,
    current_user: User,
) -> IngestionJob:
    """
    Idempotently enqueues an asynchronous document ingestion job.

    Atomicity is enforced by the database: ``active_document_id`` is unique for queued/processing
    jobs, so concurrent requests across processes cannot create two active jobs for one document.
    """
    # Recover expired leases left behind by a crashed worker before checking for duplicates.
    recover_stale_jobs(db, document_id=document_id)

    doc = get_document(db, document_id=document_id, current_user=current_user)
    _require_write_access(db, current_user, doc)

    existing_active = _active_job_for_document(db, doc.id)
    if existing_active:
        logger.info("Returning existing active ingestion job %s for doc %s", existing_active.id, doc.id)
        return existing_active

    job = IngestionJob(
        document_id=doc.id,
        patient_id=doc.patient_id,
        status="queued",
        attempts=0,
        max_attempts=3,
        error_message=None,
        active_document_id=doc.id,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        # Another process won the enqueue race; return its job instead of creating a duplicate.
        db.rollback()
        existing_active = _active_job_for_document(db, doc.id)
        if existing_active:
            logger.info(
                "Concurrent enqueue detected; returning existing active job %s for doc %s",
                existing_active.id,
                doc.id,
            )
            return existing_active
        raise
    db.refresh(job)

    _dispatch_job(db, job, doc.id, current_user.id)

    log_audit_event(
        db,
        action="DOCUMENT_INGESTION_QUEUED",
        resource_type="documents",
        user_id=current_user.id,
        resource_id=doc.id,
        patient_id=doc.patient_id,
        status="SUCCESS",
        details={"job_id": job.id},
    )

    return job


def renew_job_lease(db: Session, job_id: str, owner: str) -> bool:
    """Extends the lease only while ``owner`` still holds the processing job."""
    now = datetime.now(UTC)
    updated = (
        db.query(IngestionJob)
        .filter(
            IngestionJob.id == job_id,
            IngestionJob.status == "processing",
            IngestionJob.lease_owner == owner,
        )
        .update(
            {
                IngestionJob.lease_expires_at: now
                + timedelta(seconds=settings.INGESTION_JOB_LEASE_SECONDS),
                IngestionJob.updated_at: now,
            },
            synchronize_session=False,
        )
    )
    db.commit()
    return bool(updated)


def _start_heartbeat(job_id: str, owner: str) -> tuple[threading.Event, threading.Thread]:
    """Starts a daemon thread that extends the job lease until the event is set."""
    stop = threading.Event()

    def _run() -> None:
        heartbeat_db: Session = SessionLocal()
        try:
            interval = max(1, settings.INGESTION_JOB_HEARTBEAT_SECONDS)
            while not stop.wait(interval):
                try:
                    if not renew_job_lease(heartbeat_db, job_id, owner):
                        logger.warning("Heartbeat stopped: lease lost for ingestion job %s.", job_id)
                        break
                except Exception as exc:  # pragma: no cover - defensive background path
                    logger.warning(
                        "Heartbeat update failed for ingestion job %s: %s",
                        job_id,
                        type(exc).__name__,
                    )
                    try:
                        heartbeat_db.rollback()
                    except Exception:
                        pass
        finally:
            heartbeat_db.close()

    thread = threading.Thread(
        target=_run,
        name=f"job-heartbeat-{job_id[:8]}",
        daemon=True,
    )
    thread.start()
    return stop, thread


def _execute_background_job(job_id: str, document_id: str, user_id: str) -> None:
    """Worker task executed in a background thread with an isolated database session."""
    worker_db: Session = SessionLocal()
    owner = str(uuid.uuid4())
    heartbeat_stop: threading.Event | None = None
    heartbeat_thread: threading.Thread | None = None
    try:
        job = worker_db.query(IngestionJob).filter(IngestionJob.id == job_id).first()
        if not job:
            return

        user = worker_db.query(User).filter(User.id == user_id).first()
        if not user:
            job.status = "dead_letter"
            job.error_message = "The user who requested this ingestion job no longer exists."
            job.updated_at = datetime.now(UTC)
            job.active_document_id = None
            job.lease_owner = None
            job.lease_expires_at = None
            worker_db.commit()
            logger.error("Ingestion job %s cannot run because its requesting user is missing.", job_id)
            return

        # Atomically claim the job and establish its lease. A duplicate dispatch (for example a
        # retry racing the original executor task) cannot run the ingestion pipeline twice.
        now = datetime.now(UTC)
        lease_until = now + timedelta(seconds=settings.INGESTION_JOB_LEASE_SECONDS)
        try:
            claimed = (
                worker_db.query(IngestionJob)
                .filter(IngestionJob.id == job_id, IngestionJob.status == "queued")
                .update(
                    {
                        IngestionJob.status: "processing",
                        IngestionJob.attempts: IngestionJob.attempts + 1,
                        IngestionJob.updated_at: now,
                        IngestionJob.active_document_id: document_id,
                        IngestionJob.lease_owner: owner,
                        IngestionJob.lease_expires_at: lease_until,
                    },
                    synchronize_session=False,
                )
            )
            worker_db.commit()
        except IntegrityError:
            worker_db.rollback()
            logger.info(
                "Skipping ingestion job %s because another active job owns document %s.",
                job_id,
                document_id,
            )
            return
        if not claimed:
            logger.info("Skipping ingestion job %s because it is no longer queued.", job_id)
            return
        worker_db.refresh(job)

        heartbeat_stop, heartbeat_thread = _start_heartbeat(job_id, owner)

        storage = get_storage()
        ingest_document(
            db=worker_db,
            storage=storage,
            document_id=document_id,
            current_user=user,
        )

        completed = (
            worker_db.query(IngestionJob)
            .filter(
                IngestionJob.id == job_id,
                IngestionJob.status == "processing",
                IngestionJob.lease_owner == owner,
            )
            .update(
                {
                    IngestionJob.status: "completed",
                    IngestionJob.error_message: None,
                    IngestionJob.updated_at: datetime.now(UTC),
                    IngestionJob.active_document_id: None,
                    IngestionJob.lease_owner: None,
                    IngestionJob.lease_expires_at: None,
                },
                synchronize_session=False,
            )
        )
        worker_db.commit()
        if completed:
            logger.info(
                "Asynchronous ingestion job %s for doc %s completed successfully.", job_id, document_id
            )
        else:
            logger.warning(
                "Ingestion job %s finished after its lease was lost; leaving the job status unchanged.",
                job_id,
            )

    except Exception as exc:
        logger.error("Asynchronous ingestion job %s failed: %s", job_id, exc, exc_info=True)
        try:
            worker_db.rollback()
            job = worker_db.query(IngestionJob).filter(IngestionJob.id == job_id).first()
            if job and job.lease_owner == owner:
                job.error_message = str(exc)
                if job.attempts >= job.max_attempts:
                    job.status = "dead_letter"
                else:
                    job.status = "failed"
                job.updated_at = datetime.now(UTC)
                job.active_document_id = None
                job.lease_owner = None
                job.lease_expires_at = None
                worker_db.commit()
            elif job:
                logger.warning(
                    "Not updating failed job %s because its lease is owned by another worker.", job_id
                )
        except Exception as update_err:
            logger.error("Could not update failed job status for %s: %s", job_id, update_err)
    finally:
        if heartbeat_stop is not None:
            heartbeat_stop.set()
        if heartbeat_thread is not None:
            heartbeat_thread.join(timeout=5)
        worker_db.close()


def get_ingestion_job(
    db: Session,
    job_id: str,
    current_user: User,
    min_permission: str = "read",
) -> IngestionJob:
    """Retrieves an ingestion job, enforcing patient permission on its document."""
    job = db.query(IngestionJob).filter(IngestionJob.id == job_id).first()
    if not job:
        raise EntityNotFoundError(f"Ingestion job '{job_id}' not found.")
    doc = get_document(db, document_id=job.document_id, current_user=current_user)
    if doc.patient_id and not check_user_patient_access(
        db, current_user, doc.patient_id, min_permission=min_permission
    ):
        raise AuthorizationError(
            f"User is not authorized to access documents for patient '{doc.patient_id}'."
        )
    return job


def retry_ingestion_job(
    db: Session,
    storage: DocumentStorageBackend,
    job_id: str,
    current_user: User,
) -> IngestionJob:
    """Atomically resets and retries a failed or dead-letter job."""
    job = get_ingestion_job(db, job_id=job_id, current_user=current_user, min_permission="write")

    # A previous worker may have died while the job was marked processing. Reconcile expired
    # leases first so an operator can retry instead of being told the job is still active.
    recover_stale_jobs(db, document_id=job.document_id)
    db.refresh(job)

    if job.status in _ACTIVE_STATUSES:
        return job

    now = datetime.now(UTC)
    previous_attempts = job.attempts
    try:
        updated = (
            db.query(IngestionJob)
            .filter(
                IngestionJob.id == job.id,
                IngestionJob.status.notin_(_ACTIVE_STATUSES),
            )
            .update(
                {
                    IngestionJob.status: "queued",
                    IngestionJob.attempts: 0,
                    IngestionJob.error_message: None,
                    IngestionJob.updated_at: now,
                    IngestionJob.active_document_id: job.document_id,
                    IngestionJob.lease_owner: None,
                    IngestionJob.lease_expires_at: None,
                },
                synchronize_session=False,
            )
        )
        db.commit()
    except IntegrityError:
        # Another active job already owns the document; return it instead of double-dispatching.
        db.rollback()
        existing_active = _active_job_for_document(db, job.document_id)
        if existing_active:
            return existing_active
        raise

    if not updated:
        # A concurrent retry won the atomic status transition.
        db.rollback()
        db.refresh(job)
        return job

    db.refresh(job)
    _dispatch_job(db, job, job.document_id, current_user.id)

    log_audit_event(
        db,
        action="DOCUMENT_INGESTION_RETRIED",
        resource_type="documents",
        user_id=current_user.id,
        resource_id=job.document_id,
        patient_id=job.patient_id,
        status="SUCCESS",
        details={"job_id": job.id, "previous_attempts": previous_attempts},
    )

    return job
