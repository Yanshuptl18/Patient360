"""Tests for durable S3/R2-compatible ObjectStorageProvider, checksum integrity, and OCR-gated ingestion."""

import hashlib
import io
from pathlib import Path

import httpx
import pymupdf
import pytest
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from backend.core.config import Settings
from backend.core.exceptions import Patient360Exception
from backend.documents.service import upload_document
from backend.documents.storage import (
    DocumentStorage,
    ObjectStorageProvider,
    _sign_aws_v4,
    get_storage,
    validate_storage_key,
    verify_file_integrity,
)
from backend.ingestion.service import ingest_document
from backend.models.document import Document


def _make_fake_s3_client(store: dict[str, bytes], *, fail_status: int | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if fail_status is not None:
            return httpx.Response(fail_status, text="simulated storage outage")
        key = request.url.path.lstrip("/")
        if request.method == "PUT":
            store[key] = request.content
            return httpx.Response(200)
        if request.method == "GET":
            if key not in store:
                return httpx.Response(404)
            return httpx.Response(200, content=store[key])
        if request.method == "HEAD":
            return httpx.Response(200 if key in store else 404)
        if request.method == "DELETE":
            if key not in store:
                return httpx.Response(404)
            del store[key]
            return httpx.Response(204)
        return httpx.Response(405)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_object_storage_full_lifecycle_and_health() -> None:
    store: dict[str, bytes] = {}
    client = _make_fake_s3_client(store)
    provider = ObjectStorageProvider(
        endpoint="https://example-account.r2.cloudflarestorage.com",
        bucket="patient360-docs",
        region="auto",
        access_key_id="TESTKEYID",
        secret_access_key="TESTSECRETKEY",
        prefix="documents",
        provider_name="r2",
        client=client,
    )

    content = b"%PDF-1.4\nhello durable world\n%%EOF"
    file_hash = hashlib.sha256(content).hexdigest()
    key = provider.save_file(content, file_hash)
    assert key == f"{file_hash[:2]}/{file_hash}.pdf"
    assert provider.exists(key) is True
    assert provider.read_file(key) == content
    assert verify_file_integrity(content, file_hash) is True

    ok, latency, msg = provider.check_health()
    assert ok is True
    assert latency >= 1
    assert "r2" in msg.lower()

    assert provider.delete_file(key) is True
    assert provider.exists(key) is False
    assert provider.delete_file(key) is False

    with pytest.raises(FileNotFoundError):
        provider.read_file(key)


def test_object_storage_handles_provider_failure_cleanly() -> None:
    provider = ObjectStorageProvider(
        endpoint="https://example-account.r2.cloudflarestorage.com",
        bucket="patient360-docs",
        region="auto",
        access_key_id="TESTKEYID",
        secret_access_key="TESTSECRETKEY",
        client=_make_fake_s3_client({}, fail_status=503),
    )
    valid_hash = "a" * 64
    with pytest.raises(OSError, match="HTTP 503"):
        provider.save_file(b"%PDF-1.4\n", valid_hash)
    with pytest.raises(OSError, match="HTTP 503"):
        provider.read_file(f"{valid_hash[:2]}/{valid_hash}.pdf")
    assert provider.delete_file(f"{valid_hash[:2]}/{valid_hash}.pdf") is False
    ok, _, msg = provider.check_health()
    assert ok is False
    assert "503" in msg


def test_object_storage_never_falls_back_to_tmp_when_unconfigured(monkeypatch: pytest.MonkeyPatch) -> None:
    import backend.documents.storage as storage_mod

    monkeypatch.setattr(storage_mod.settings, "STORAGE_MODE", "object_storage")
    monkeypatch.setattr(storage_mod.settings, "OBJECT_STORAGE_ENDPOINT", "")
    monkeypatch.setattr(storage_mod.settings, "OBJECT_STORAGE_BUCKET", "")
    monkeypatch.setattr(storage_mod.settings, "OBJECT_STORAGE_ACCESS_KEY_ID", "")
    monkeypatch.setattr(storage_mod.settings, "OBJECT_STORAGE_SECRET_ACCESS_KEY", "")

    with pytest.raises(Patient360Exception) as exc_info:
        get_storage()
    assert exc_info.value.code == "STORAGE_NOT_CONFIGURED"
    assert exc_info.value.status_code == 503


def test_production_config_requires_object_storage_credentials() -> None:
    with pytest.raises(ValueError, match="OBJECT_STORAGE_ENDPOINT"):
        Settings(
            ENVIRONMENT="production",
            DEBUG=False,
            DEMO_MODE=False,
            EXPOSE_DEV_OTP=False,
            ALLOW_DEV_FALLBACKS=False,
            SECRET_KEY="x" * 40,
            DATABASE_URL="postgresql+psycopg2://user:pass@db.example.com:5432/app?sslmode=require",
            WEAVIATE_URL="https://example.weaviate.cloud",
            WEAVIATE_API_KEY="weaviate-test-key",
            CORS_ORIGINS=["https://app.example.com"],
            LLM_PROVIDER="gemini",
            GEMINI_API_KEY="gem-test-key",
            STORAGE_MODE="object_storage",
        )


def test_storage_key_and_sigv4_reject_traversal() -> None:
    with pytest.raises(ValueError, match="Path traversal"):
        validate_storage_key("../../etc/passwd")
    with pytest.raises(ValueError, match="Path traversal"):
        validate_storage_key("/absolute/key.pdf")

    url, headers = _sign_aws_v4(
        method="PUT",
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        object_key="bucket/documents/aa/bb.pdf",
        region="auto",
        access_key="AKID",
        secret_key="SECRET",
        payload=b"hello",
    )
    assert url == "https://acct.r2.cloudflarestorage.com/bucket/documents/aa/bb.pdf"
    assert headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKID/")


def test_ingestion_detects_checksum_corruption(
    db: Session,
    tmp_path: Path,
) -> None:
    from backend.auth.service import get_user_by_email

    admin_user = get_user_by_email(db, "admin@patient360.org")
    assert admin_user is not None

    storage = DocumentStorage(base_dir=tmp_path)
    doc_bytes = b"%PDF-1.4\noriginal valid bytes\n%%EOF"
    doc, _ = upload_document(
        db=db,
        storage=storage,
        file_bytes=doc_bytes,
        title="Integrity Test",
        doc_type="research_paper",
        current_user=admin_user,
    )
    # Tamper with stored binary on disk
    abs_path = storage.get_absolute_path(doc.file_path)
    abs_path.write_bytes(b"%PDF-1.4\ncorrupted bytes\n%%EOF")

    with pytest.raises(Patient360Exception) as exc_info:
        ingest_document(db=db, storage=storage, document_id=doc.id, current_user=admin_user)
    assert exc_info.value.status_code == 500
    assert "SHA-256 integrity verification" in exc_info.value.message

    refreshed = db.query(Document).filter(Document.id == doc.id).one()
    assert refreshed.ingestion_status == "failed"


def test_ingestion_fails_honestly_on_image_only_pdf_when_ocr_unavailable(
    db: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.auth.service import get_user_by_email

    admin_user = get_user_by_email(db, "admin@patient360.org")
    assert admin_user is not None
    monkeypatch.setattr("backend.ingestion.ocr.get_tesseract_cmd", lambda: None)

    # Create scanned image-only PDF
    img = Image.new("RGB", (400, 300), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "Lab Result: Glucose 140 mg/dL", fill=(0, 0, 0))
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    pdf = pymupdf.open()
    page = pdf.new_page(width=400, height=300)
    page.insert_image(pymupdf.Rect(0, 0, 400, 300), stream=img_buf.getvalue())
    pdf_bytes = bytes(pdf.tobytes())
    pdf.close()

    storage = DocumentStorage(base_dir=tmp_path)
    doc, _ = upload_document(
        db=db,
        storage=storage,
        file_bytes=pdf_bytes,
        title="Scanned Only Note",
        doc_type="research_paper",
        current_user=admin_user,
    )

    with pytest.raises(Patient360Exception) as exc_info:
        ingest_document(db=db, storage=storage, document_id=doc.id, current_user=admin_user)
    assert "OCR" in exc_info.value.message

    refreshed = db.query(Document).filter(Document.id == doc.id).one()
    assert refreshed.ingestion_status == "failed"
    assert "OCR" in (refreshed.error_message or "")
