"""Unit tests for the shared in-memory rate limiter and trusted-proxy handling."""

from collections.abc import Iterator

import pytest
from starlette.requests import Request

from backend.core.config import settings
from backend.core.exceptions import Patient360Exception
from backend.core.rate_limit import (
    SlidingWindowRateLimiter,
    enforce_rate_limit,
    get_client_ip,
    rate_limiter,
)


@pytest.fixture(autouse=True)
def reset_shared_limiter() -> Iterator[None]:
    rate_limiter.reset()
    yield
    rate_limiter.reset()


def _request(client_host: str, forwarded_for: str | None = None) -> Request:
    headers = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode("ascii")))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "scheme": "http",
            "query_string": b"",
            "headers": headers,
            "client": (client_host, 12345),
            "server": ("testserver", 80),
        }
    )


def test_sliding_window_allows_limit_then_rejects_with_retry_after() -> None:
    limiter = SlidingWindowRateLimiter()

    assert limiter.is_allowed("scope", "key", limit=2, window_seconds=60) == (True, 0)
    assert limiter.is_allowed("scope", "key", limit=2, window_seconds=60) == (True, 0)

    allowed, retry_after = limiter.is_allowed("scope", "key", limit=2, window_seconds=60)
    assert allowed is False
    assert retry_after >= 1

    # Independent keys are not affected by another key exhausting its window.
    assert limiter.is_allowed("scope", "other-key", limit=1, window_seconds=60) == (True, 0)


def test_x_forwarded_for_is_ignored_when_no_trusted_proxy_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "")
    request = _request("127.0.0.1", forwarded_for="203.0.113.9")

    assert get_client_ip(request) == "127.0.0.1"


def test_x_forwarded_for_is_ignored_when_direct_peer_is_not_trusted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "10.0.0.1")
    request = _request("127.0.0.1", forwarded_for="203.0.113.9")

    assert get_client_ip(request) == "127.0.0.1"


def test_x_forwarded_for_uses_rightmost_untrusted_hop_from_trusted_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "127.0.0.1,10.0.0.0/8")
    request = _request("127.0.0.1", forwarded_for="198.51.100.7, 10.0.0.5")

    assert get_client_ip(request) == "198.51.100.7"


def test_invalid_forwarded_for_entries_fall_back_to_direct_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "127.0.0.1")
    request = _request("127.0.0.1", forwarded_for="not-an-ip")

    assert get_client_ip(request) == "127.0.0.1"


def test_trusted_proxy_without_forwarded_header_uses_direct_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A trusted proxy that omits X-Forwarded-For must not break client resolution."""
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "127.0.0.1")
    request = _request("127.0.0.1")

    assert get_client_ip(request) == "127.0.0.1"


def test_x_real_ip_is_not_trusted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only X-Forwarded-For (with a trusted peer) may override the socket address."""
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "127.0.0.1")
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "scheme": "http",
            "query_string": b"",
            "headers": [(b"x-real-ip", b"203.0.113.55")],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
    )

    assert get_client_ip(request) == "127.0.0.1"


def test_spoofed_leftmost_forwarded_hop_is_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A client-supplied left-most XFF entry cannot become the rate-limit identity."""
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "127.0.0.1,10.0.0.0/8")
    # Client forges 1.2.3.4; the proxy appends the real peer 198.51.100.8, then 10.0.0.5.
    request = _request("127.0.0.1", forwarded_for="1.2.3.4, 198.51.100.8, 10.0.0.5")

    assert get_client_ip(request) == "198.51.100.8"


def test_distinct_clients_behind_trusted_proxy_have_independent_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per-IP limits must not collapse different clients onto the proxy's address."""
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "127.0.0.1")
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    client_a = _request("127.0.0.1", forwarded_for="198.51.100.30")
    client_b = _request("127.0.0.1", forwarded_for="198.51.100.31")

    enforce_rate_limit(client_a, scope="unit:proxy", limit=1, window_seconds=60)
    with pytest.raises(Patient360Exception):
        enforce_rate_limit(client_a, scope="unit:proxy", limit=1, window_seconds=60)

    # A different real client behind the same proxy is unaffected.
    enforce_rate_limit(client_b, scope="unit:proxy", limit=1, window_seconds=60)


def test_enforce_rate_limit_raises_consistent_429_with_retry_after_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    request = _request("198.51.100.20")

    enforce_rate_limit(request, scope="unit:test", limit=1, window_seconds=60)

    with pytest.raises(Patient360Exception) as exc_info:
        enforce_rate_limit(request, scope="unit:test", limit=1, window_seconds=60)

    exc = exc_info.value
    assert exc.status_code == 429
    assert exc.code == "RATE_LIMITED"
    assert int(exc.headers["Retry-After"]) >= 1


def test_enforce_rate_limit_is_a_noop_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    request = _request("198.51.100.21")

    for _ in range(5):
        enforce_rate_limit(request, scope="unit:disabled", limit=1, window_seconds=60)
