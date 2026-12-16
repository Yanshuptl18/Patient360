"""Phase 3 verification tests: Ollama health-check precision (offline) & live Ollama/OCR checks."""

import os
from unittest.mock import MagicMock, patch

import pytest

from backend.ingestion.ocr import is_tesseract_available
from backend.rag.llm import OllamaLLMProvider

LIVE_INFRA_ENABLED = os.environ.get("RUN_LIVE_INFRA_TESTS") == "1"


def test_ollama_check_health_requires_exact_model_tag() -> None:
    """check_health must not falsely match qwen3:4b when only qwen3-8b-local:latest is installed."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "models": [{"name": "qwen3-8b-local:latest"}, {"name": "qwen2.5-coder:7b"}]
    }

    provider_missing = OllamaLLMProvider(model_name="qwen3:4b")
    with patch("httpx.Client.get", return_value=mock_resp):
        ok, _, msg = provider_missing.check_health()
    assert ok is False
    assert "missing" in msg.lower()

    provider_present = OllamaLLMProvider(model_name="qwen2.5-coder:7b")
    with patch("httpx.Client.get", return_value=mock_resp):
        ok_p, _, msg_p = provider_present.check_health()
    assert ok_p is True
    assert "online" in msg_p.lower()


def test_ollama_timeout_raises_runtime_error() -> None:
    """Ollama timeout must raise an explicit RuntimeError rather than silently returning mock data."""
    import httpx

    provider = OllamaLLMProvider(model_name="qwen2.5-coder:7b", timeout_seconds=1.0)
    with patch("httpx.Client.post", side_effect=httpx.TimeoutException("timed out")):
        with pytest.raises(RuntimeError, match="timed out"):
            provider.generate_answer("Query", "System")


@pytest.mark.skipif(not LIVE_INFRA_ENABLED, reason="Live Ollama tests require RUN_LIVE_INFRA_TESTS=1")
def test_live_ollama_generation_and_structured_json() -> None:
    """Verifies live Ollama inference on localhost:11434 using installed qwen2.5-coder:7b."""
    provider = OllamaLLMProvider(model_name="qwen2.5-coder:7b", timeout_seconds=45.0)
    ok, _, _ = provider.check_health()
    if not ok:
        pytest.skip("qwen2.5-coder:7b is not installed in local Ollama")

    resp = provider.generate_answer(
        prompt="Context: Synthetic patient HbA1c is 6.8%.\nQuestion: What is the HbA1c?",
        system_prompt="Answer concisely using only the provided context.",
        temperature=0.0,
    )
    assert resp.provider == "ollama"
    assert "6.8" in resp.content

    structured = provider.generate_structured(
        prompt="Extract HbA1c value: 6.8%",
        system_prompt="Return JSON only.",
        schema_description='{"hba1c": "string"}',
        temperature=0.0,
    )
    assert isinstance(structured, dict)


def test_tesseract_availability_check_returns_bool() -> None:
    """is_tesseract_available returns a boolean without crashing when binary is absent."""
    assert isinstance(is_tesseract_available(), bool)
