"""Reusable in-memory rate limiting with trusted-proxy-aware client identification.

The limiter intentionally uses a bounded sliding window held in process memory, matching the
existing OTP limiter architecture. It is **not** a distributed limiter: every worker process
and every application instance keeps its own counters. Production deployments with multiple
workers or replicas must add a shared backend (for example Redis or an API gateway) for a
strict global limit.
"""

import ipaddress
import logging
import threading
import time

from fastapi import Request

from backend.core.config import settings
from backend.core.exceptions import Patient360Exception

logger = logging.getLogger(__name__)

# Bound the number of tracked keys per scope to avoid unbounded memory growth from spoofed or
# highly distributed traffic. Once exceeded, stale buckets are pruned opportunistically.
_MAX_TRACKED_KEYS_PER_SCOPE = 50_000


class SlidingWindowRateLimiter:
    """Thread-safe per-process sliding-window rate limiter."""

    def __init__(self) -> None:
        self._buckets: dict[str, dict[str, list[float]]] = {}
        self._lock = threading.Lock()

    def _prune_locked(self, bucket: dict[str, list[float]], window_seconds: float, now: float) -> None:
        window_start = now - window_seconds
        for key in list(bucket):
            recent = [ts for ts in bucket[key] if ts > window_start]
            if recent:
                bucket[key] = recent
            else:
                del bucket[key]

    def is_allowed(
        self,
        scope: str,
        key: str,
        limit: int,
        window_seconds: float,
    ) -> tuple[bool, int]:
        """
        Records a request and returns ``(allowed, retry_after_seconds)``.

        The first ``limit`` requests in the rolling window are allowed. The next request is
        rejected and receives a Retry-After hint based on the oldest tracked request.
        """
        now = time.monotonic()
        window_start = now - window_seconds

        with self._lock:
            bucket = self._buckets.setdefault(scope, {})
            if len(bucket) > _MAX_TRACKED_KEYS_PER_SCOPE:
                self._prune_locked(bucket, window_seconds, now)

            timestamps = [ts for ts in bucket.get(key, []) if ts > window_start]
            if len(timestamps) >= limit:
                retry_after = max(1, int(window_seconds - (now - timestamps[0])) + 1)
                bucket[key] = timestamps
                return False, retry_after

            timestamps.append(now)
            bucket[key] = timestamps
            return True, 0

    def reset(self) -> None:
        """Clears all tracked state. Intended for tests and operational resets."""
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def _trusted_proxy_networks(raw_value: str) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for raw_entry in raw_value.split(","):
        entry = raw_entry.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid TRUSTED_PROXY_IPS entry during rate-limit evaluation.")
    return networks


def _is_trusted_proxy(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    return any(address in network for network in networks)


def get_client_ip(request: Request) -> str:
    """
    Resolves the effective client address.

    ``X-Forwarded-For`` is only consulted when the direct socket peer is listed in
    ``TRUSTED_PROXY_IPS``. This prevents arbitrary clients from bypassing per-IP limits by
    forging the header. When multiple proxy hops are present, the right-most untrusted address
    in the chain is selected.
    """
    direct_host = request.client.host if request.client else "unknown"
    trusted_networks = _trusted_proxy_networks(settings.TRUSTED_PROXY_IPS)
    if not trusted_networks:
        return direct_host

    direct_ip = _parse_ip(direct_host)
    if direct_ip is None or not _is_trusted_proxy(direct_ip, trusted_networks):
        return direct_host

    forwarded_for = request.headers.get("x-forwarded-for")
    if not forwarded_for:
        return direct_host

    for candidate in reversed([part.strip() for part in forwarded_for.split(",") if part.strip()]):
        candidate_ip = _parse_ip(candidate)
        if candidate_ip is None:
            continue
        if not _is_trusted_proxy(candidate_ip, trusted_networks):
            return str(candidate_ip)
    return direct_host


def enforce_rate_limit(
    request: Request,
    *,
    scope: str,
    limit: int,
    window_seconds: int,
) -> None:
    """Raises a consistent HTTP 429 when the caller exceeds the configured scope limit."""
    if not settings.RATE_LIMIT_ENABLED:
        return

    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.is_allowed(scope, client_ip, limit, window_seconds)
    if allowed:
        return

    logger.warning("Rate limit exceeded for scope=%s", scope)
    raise Patient360Exception(
        message="Too many requests. Please wait before trying again.",
        code="RATE_LIMITED",
        status_code=429,
        headers={"Retry-After": str(retry_after)},
    )
