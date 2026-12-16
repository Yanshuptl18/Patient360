"""add ingestion job lease and atomic active-job lock

Revision ID: 3f7a9c1d2e40
Revises: 9a1b2c3d4e5f
Create Date: 2026-12-16 00:30:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3f7a9c1d2e40"
down_revision: str | Sequence[str] | None = "9a1b2c3d4e5f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "ingestion_jobs",
        sa.Column("active_document_id", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("lease_owner", sa.String(length=36), nullable=True),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Backfill the active lock for pre-existing in-flight jobs. If legacy duplicate active jobs
    # exist for one document, keep the most recently updated one and fail the rest so the unique
    # index can be created safely.
    connection = op.get_bind()
    duplicate_rows = connection.execute(
        sa.text(
            """
            SELECT document_id, id
            FROM ingestion_jobs
            WHERE status IN ('queued', 'processing')
            ORDER BY document_id, updated_at DESC, id DESC
            """
        )
    ).fetchall()
    seen_documents: set[str] = set()
    for document_id, job_id in duplicate_rows:
        if document_id in seen_documents:
            connection.execute(
                sa.text(
                    """
                    UPDATE ingestion_jobs
                    SET status = 'failed',
                        error_message = 'Superseded by a newer active job during lease migration.',
                        active_document_id = NULL
                    WHERE id = :job_id
                    """
                ),
                {"job_id": job_id},
            )
        else:
            seen_documents.add(document_id)
            connection.execute(
                sa.text(
                    """
                    UPDATE ingestion_jobs
                    SET active_document_id = :document_id
                    WHERE id = :job_id
                    """
                ),
                {"document_id": document_id, "job_id": job_id},
            )

    op.create_index(
        op.f("ix_ingestion_jobs_active_document_id"),
        "ingestion_jobs",
        ["active_document_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_ingestion_jobs_lease_expires_at"),
        "ingestion_jobs",
        ["lease_expires_at"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_ingestion_jobs_lease_expires_at"), table_name="ingestion_jobs")
    op.drop_index(op.f("ix_ingestion_jobs_active_document_id"), table_name="ingestion_jobs")
    op.drop_column("ingestion_jobs", "lease_expires_at")
    op.drop_column("ingestion_jobs", "lease_owner")
    op.drop_column("ingestion_jobs", "active_document_id")
