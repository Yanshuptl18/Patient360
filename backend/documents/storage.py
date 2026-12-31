"""Provider-independent document storage adapters with integrity verification and path isolation.

Supports:
- ``LocalStorageProvider`` (alias ``DocumentStorage``) for local development, tests, and mounted
  persistent disks.
- ``ObjectStorageProvider`` for S3-compatible durable object storage (Cloudflare R2 free tier,
  AWS S3, Backblaze B2, MinIO) signed with standard AWS Signature V4 over ``httpx`` (no heavy
  ``boto3`` runtime dependency).
"""

import hashlib
import hmac
import logging
import os
import re
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlsplit

import httpx

from backend.core.config import settings
from backend.core.exceptions import Patient360Exception

logger = logging.getLogger(__name__)

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9/_\-\.]+$")


def validate_file_hash(file_hash: str) -> None:
    """Rejects invalid content hashes before building storage paths or object keys."""
    if _SHA256_RE.fullmatch(file_hash) is None:
        raise ValueError("file_hash must be a lowercase SHA-256 hex digest")


def validate_storage_key(relative_path: str) -> str:
    """Validates a POSIX relative storage key and rejects traversal or control characters."""
    cleaned = relative_path.strip().replace("\\", "/")
    if (
        not cleaned
        or cleaned.startswith("/")
        or ".." in cleaned.split("/")
        or _SAFE_KEY_RE.fullmatch(cleaned) is None
    ):
        raise ValueError("Path traversal attempt detected.")
    return cleaned


def verify_file_integrity(content: bytes, expected_sha256: str) -> bool:
    """Verifies raw document bytes match their recorded SHA-256 checksum."""
    validate_file_hash(expected_sha256)
    actual = hashlib.sha256(content).hexdigest()
    return hmac.compare_digest(actual, expected_sha256)


class DocumentStorageBackend(Protocol):
    """Storage operations required by document and ingestion services."""

    def save_file(self, content: bytes, file_hash: str) -> str: ...

    def read_file(self, relative_path: str) -> bytes: ...

    def delete_file(self, relative_path: str) -> bool: ...

    def exists(self, relative_path: str) -> bool: ...


class DocumentStorage:
    """Local filesystem adapter; production use requires a mounted persistent volume."""

    provider_name: str = "local"
    is_durable: bool = False

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = (base_dir or settings.storage_path).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.is_durable = settings.STORAGE_MODE == "persistent"

    def save_file(self, content: bytes, file_hash: str) -> str:
        """
        Saves file bytes to disk using a partitioned hash path: {hash[:2]}/{hash}.pdf.
        Returns the relative file path for database storage.
        """
        validate_file_hash(file_hash)

        partition_dir = self.base_dir / file_hash[:2]
        partition_dir.mkdir(parents=True, exist_ok=True)

        target_file = partition_dir / f"{file_hash}.pdf"
        descriptor, temporary_name = tempfile.mkstemp(
            dir=partition_dir,
            prefix=f".{file_hash[:8]}-",
            suffix=".tmp",
        )
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, target_file)
        except Exception:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise

        logger.debug("Saved file %s to %s", file_hash[:8], target_file)
        return f"{file_hash[:2]}/{file_hash}.pdf"

    def get_absolute_path(self, relative_path: str) -> Path:
        """Resolves relative file path to absolute path, preventing path traversal."""
        resolved = (self.base_dir / relative_path).resolve()
        if resolved == self.base_dir or not resolved.is_relative_to(self.base_dir):
            raise ValueError("Path traversal attempt detected.")
        return resolved

    def read_file(self, relative_path: str) -> bytes:
        """Reads file bytes from disk."""
        abs_path = self.get_absolute_path(relative_path)
        if not abs_path.exists():
            raise FileNotFoundError(f"File not found at {relative_path}")
        return abs_path.read_bytes()

    def delete_file(self, relative_path: str) -> bool:
        """Deletes file from disk if present."""
        try:
            abs_path = self.get_absolute_path(relative_path)
            if abs_path.exists():
                abs_path.unlink()
                logger.info("Unlinked file at %s", relative_path)
                return True
            return False
        except Exception as exc:
            logger.warning("Could not delete file %s: %s", relative_path, exc)
            return False

    def exists(self, relative_path: str) -> bool:
        """Checks if file exists on disk."""
        try:
            return self.get_absolute_path(relative_path).exists()
        except Exception:
            return False

    def check_health(self) -> tuple[bool, int, str]:
        """Verifies the local directory is writable via a unique temporary probe."""
        start = time.perf_counter()
        self.base_dir.mkdir(parents=True, exist_ok=True)
        probe = self.base_dir / f".probe_check_{os.getpid()}_{time.monotonic_ns()}.tmp"
        try:
            probe.write_text("probe", encoding="utf-8")
        finally:
            probe.unlink(missing_ok=True)
        latency_ms = int((time.perf_counter() - start) * 1000)
        return True, latency_ms, "Local storage is writable"


LocalStorageProvider = DocumentStorage


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sign_aws_v4(
    *,
    method: str,
    endpoint_url: str,
    object_key: str,
    region: str,
    access_key: str,
    secret_key: str,
    payload: bytes = b"",
    extra_headers: dict[str, str] | None = None,
    service: str = "s3",
    now: datetime | None = None,
) -> tuple[str, dict[str, str]]:
    """Computes AWS Signature Version 4 headers for path-style S3/R2 requests."""
    timestamp = now or datetime.now(UTC)
    amz_date = timestamp.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = timestamp.strftime("%Y%m%d")

    parsed = urlsplit(endpoint_url.rstrip("/"))
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("OBJECT_STORAGE_ENDPOINT must include a valid scheme and host.")

    base_path = parsed.path.rstrip("/")
    canonical_uri = f"{base_path}/{quote(object_key.lstrip('/'), safe='/')}"
    if not canonical_uri.startswith("/"):
        canonical_uri = "/" + canonical_uri

    payload_hash = hashlib.sha256(payload).hexdigest()
    headers: dict[str, str] = {
        "host": parsed.netloc,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if extra_headers:
        for k, v in extra_headers.items():
            headers[k.lower()] = v.strip()

    sorted_header_keys = sorted(headers.keys())
    canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted_header_keys)
    signed_headers = ";".join(sorted_header_keys)
    canonical_request = "\n".join(
        [method.upper(), canonical_uri, "", canonical_headers, signed_headers, payload_hash]
    )

    credential_scope = f"{date_stamp}/{region}/{service}/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    k_date = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    k_signing = _hmac_sha256(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    headers["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    url = f"{parsed.scheme}://{parsed.netloc}{canonical_uri}"
    return url, headers


class ObjectStorageProvider:
    """S3-compatible durable object storage adapter (Cloudflare R2, AWS S3, Backblaze B2, MinIO)."""

    is_durable: bool = True

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        bucket: str | None = None,
        region: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        prefix: str | None = None,
        provider_name: str | None = None,
        timeout_seconds: float | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.provider_name = (provider_name or settings.OBJECT_STORAGE_PROVIDER).strip().lower()
        self.endpoint = (endpoint if endpoint is not None else settings.OBJECT_STORAGE_ENDPOINT).strip().rstrip("/")
        self.bucket = (bucket if bucket is not None else settings.OBJECT_STORAGE_BUCKET).strip()
        self.region = (region if region is not None else settings.OBJECT_STORAGE_REGION).strip() or "auto"
        self.access_key_id = (
            access_key_id if access_key_id is not None else settings.OBJECT_STORAGE_ACCESS_KEY_ID
        ).strip()
        self.secret_access_key = (
            secret_access_key
            if secret_access_key is not None
            else settings.OBJECT_STORAGE_SECRET_ACCESS_KEY
        ).strip()
        raw_prefix = prefix if prefix is not None else settings.OBJECT_STORAGE_PREFIX
        self.prefix = raw_prefix.strip().strip("/")
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else settings.OBJECT_STORAGE_TIMEOUT_SECONDS
        self._client = client

        if not self.is_configured():
            raise Patient360Exception(
                message="Durable object storage is not configured. Set OBJECT_STORAGE_* credentials.",
                code="STORAGE_NOT_CONFIGURED",
                status_code=503,
            )

    def is_configured(self) -> bool:
        return bool(
            self.endpoint
            and self.bucket
            and self.access_key_id
            and self.secret_access_key
        )

    def _object_key(self, relative_path: str) -> str:
        safe_rel = validate_storage_key(relative_path)
        key = f"{self.prefix}/{safe_rel}" if self.prefix else safe_rel
        return f"{self.bucket}/{key}"

    def _request(
        self,
        method: str,
        relative_path: str,
        *,
        payload: bytes = b"",
        extra_headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        obj_key = self._object_key(relative_path)
        url, headers = _sign_aws_v4(
            method=method,
            endpoint_url=self.endpoint,
            object_key=obj_key,
            region=self.region,
            access_key=self.access_key_id,
            secret_key=self.secret_access_key,
            payload=payload,
            extra_headers=extra_headers,
        )
        if self._client is not None:
            return self._client.request(
                method,
                url,
                headers=headers,
                content=payload if payload else None,
                timeout=self.timeout_seconds,
            )
        with httpx.Client(timeout=self.timeout_seconds) as client:
            return client.request(
                method,
                url,
                headers=headers,
                content=payload if payload else None,
            )

    def save_file(self, content: bytes, file_hash: str) -> str:
        """Uploads PDF bytes to content-addressed object key with integrity metadata."""
        validate_file_hash(file_hash)
        rel_key = f"{file_hash[:2]}/{file_hash}.pdf"
        try:
            response = self._request(
                "PUT",
                rel_key,
                payload=content,
                extra_headers={
                    "content-type": "application/pdf",
                    "x-amz-meta-sha256": file_hash,
                },
            )
        except httpx.HTTPError as exc:
            logger.error("Object storage upload failed (%s): %s", self.provider_name, type(exc).__name__)
            raise OSError(f"Object storage upload error: {type(exc).__name__}") from exc

        if response.status_code not in (200, 201, 204):
            logger.error("Object storage PUT returned HTTP %s", response.status_code)
            raise OSError(f"Object storage upload failed with HTTP {response.status_code}")
        return rel_key

    def read_file(self, relative_path: str) -> bytes:
        """Downloads raw PDF bytes from object storage; raises FileNotFoundError on 404."""
        safe_rel = validate_storage_key(relative_path)
        try:
            response = self._request("GET", safe_rel)
        except httpx.HTTPError as exc:
            logger.error("Object storage download failed (%s): %s", self.provider_name, type(exc).__name__)
            raise OSError(f"Object storage download error: {type(exc).__name__}") from exc

        if response.status_code == 404:
            raise FileNotFoundError(f"Object not found at {safe_rel}")
        if response.status_code != 200:
            raise OSError(f"Object storage read failed with HTTP {response.status_code}")
        return response.content

    def delete_file(self, relative_path: str) -> bool:
        """Deletes object from durable storage; returns False on failure or missing object."""
        try:
            safe_rel = validate_storage_key(relative_path)
            response = self._request("DELETE", safe_rel)
            if response.status_code in (200, 204):
                logger.info("Deleted object '%s' from %s storage", safe_rel, self.provider_name)
                return True
            if response.status_code == 404:
                return False
            logger.warning("Object storage DELETE returned HTTP %s for '%s'", response.status_code, safe_rel)
            return False
        except Exception as exc:
            logger.warning("Could not delete object %s: %s", relative_path, type(exc).__name__)
            return False

    def exists(self, relative_path: str) -> bool:
        """Checks object existence via HEAD request."""
        try:
            safe_rel = validate_storage_key(relative_path)
            response = self._request("HEAD", safe_rel)
            return response.status_code == 200
        except Exception:
            return False

    def check_health(self) -> tuple[bool, int, str]:
        """Performs a lightweight write/read/delete probe against object storage."""
        start = time.perf_counter()
        probe_key = f".health/probe_{os.getpid()}_{time.monotonic_ns()}.txt"
        probe_bytes = b"patient360-storage-probe"
        try:
            put_resp = self._request(
                "PUT",
                probe_key,
                payload=probe_bytes,
                extra_headers={"content-type": "text/plain"},
            )
            if put_resp.status_code not in (200, 201, 204):
                latency_ms = max(1, int((time.perf_counter() - start) * 1000))
                return False, latency_ms, f"Object storage ({self.provider_name}) PUT probe failed with HTTP {put_resp.status_code}"
            head_resp = self._request("HEAD", probe_key)
            if head_resp.status_code != 200:
                latency_ms = max(1, int((time.perf_counter() - start) * 1000))
                return False, latency_ms, f"Object storage ({self.provider_name}) HEAD probe failed with HTTP {head_resp.status_code}"
            self._request("DELETE", probe_key)
            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            return True, latency_ms, f"Durable object storage ({self.provider_name}) bucket '{self.bucket}' verified"
        except Exception as exc:
            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            return False, latency_ms, f"Object storage ({self.provider_name}) unreachable: {type(exc).__name__}"


def is_object_storage_configured() -> bool:
    """Returns True when all required OBJECT_STORAGE_* settings are present."""
    return bool(
        settings.OBJECT_STORAGE_ENDPOINT.strip()
        and settings.OBJECT_STORAGE_BUCKET.strip()
        and settings.OBJECT_STORAGE_ACCESS_KEY_ID.strip()
        and settings.OBJECT_STORAGE_SECRET_ACCESS_KEY.strip()
    )


def get_storage() -> DocumentStorageBackend:
    """Returns the configured storage adapter; never silently falls back to /tmp in object_storage mode."""
    if settings.STORAGE_MODE == "object_storage":
        if not is_object_storage_configured():
            logger.error("STORAGE_MODE=object_storage but credentials are incomplete.")
            raise Patient360Exception(
                message="Durable object storage is not configured.",
                code="STORAGE_NOT_CONFIGURED",
                status_code=503,
            )
        return ObjectStorageProvider()

    try:
        return DocumentStorage()
    except OSError as exc:
        logger.error("Document storage backend is unavailable: %s", type(exc).__name__)
        raise Patient360Exception(
            message="Document storage is temporarily unavailable.",
            code="STORAGE_UNAVAILABLE",
            status_code=503,
        ) from exc
