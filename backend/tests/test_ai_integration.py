"""Focused tests for the Gemini LLM integration boundary.

All tests are deterministic -- no network calls, no API key required.
They verify:
  - grounding context exposes ONLY transaction + deterministic decision fields
  - system prompt carries the operational guardrails
  - request wiring sends the configured model, system instruction,
    max_output_tokens and grounded contents to the Gemini SDK
  - any failure (no key / client error / malformed response) falls back to
    the deterministic templates without leaking secrets
  - an AI failure never changes a transaction's deterministic decision data

Run with pytest from the repo root (`pytest`) or directly:
    py -3 tests/test_ai_integration.py   (from the backend directory)
"""
import json
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services import ai_service  # noqa: E402


GROUNDING_KEYS = {
    "transaction_id", "vendor", "date", "category",
    "expected_amount", "actual_amount",
    "expected_quantity", "actual_quantity",
    "expected_tax", "actual_tax",
    "variance_pct", "exception_type", "risk_level", "confidence", "status",
    "required_threshold", "threshold_passed", "decision_reason",
}

_TXN = {
    "transaction_id": "TXN-TST-1",
    "vendor": "Test Vendor",
    "transaction_date": "2026-06-01",
    "category": "Office Supplies",
    "expected_amount": 4500.00,
    "actual_amount": 4850.00,
    "expected_quantity": 20,
    "actual_quantity": 20,
    "expected_tax": 360.00,
    "actual_tax": 360.00,
    "variance_pct": 7.78,
    "exception_type": "PRICE_MISMATCH",
    "risk_level": "MEDIUM",
    "confidence": 93.0,
    "status": "HUMAN_REVIEW",
}


class _Response:
    def __init__(self, text="Gemini reply"):
        self.text = text


class _BrokenTextResponse:
    """Mimics a malformed/blocked response: accessing .text raises."""
    @property
    def text(self):
        raise ValueError("no valid content parts")


class _RecordingModels:
    def __init__(self, responder):
        self.calls = []
        self._responder = responder

    def generate_content(self, model=None, contents=None, config=None):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return self._responder()


class _ClientStub:
    def __init__(self, models):
        self.models = models


@contextmanager
def _patched(**attrs):
    attrs.setdefault("_client", None)  # always reset the cached client
    saved = {k: getattr(ai_service, k) for k in attrs}
    for k, v in attrs.items():
        setattr(ai_service, k, v)
    try:
        yield
    finally:
        for k, v in saved.items():
            setattr(ai_service, k, v)


# ---------------------------------------------------------------------------
# Grounding: AI receives exactly the transaction + decision context
# ---------------------------------------------------------------------------

def test_grounding_context_contains_only_allowed_fields():
    context = json.loads(ai_service._grounding_context(_TXN))
    assert set(context.keys()) == GROUNDING_KEYS
    # Decision fields must come from the deterministic engine, not be invented.
    assert context["required_threshold"] == 95.0
    assert context["threshold_passed"] is False
    assert "human review is required" in context["decision_reason"]


# ---------------------------------------------------------------------------
# System prompt guardrails
# ---------------------------------------------------------------------------

def test_system_prompt_guardrails():
    p = ai_service.SYSTEM_PROMPT.lower()
    assert "use only the transaction information supplied" in p
    assert "do not invent contracts, purchase orders, emails" in p
    assert "do not make the final business decision" in p
    assert "deterministic decision engine controls transaction resolution" in p
    assert "never claim that you authorized" in p
    assert "concise" in p


def test_recommendation_prompt_guardrails():
    captured = {}

    def ok_response():
        return _Response("Recommendation:\nX\nReason:\nY")

    models = _RecordingModels(ok_response)
    with _patched(GEMINI_API_KEY="dummy", _client=_ClientStub(models)):
        ai_service.recommend_resolution(_TXN)
    user_prompt = models.calls[0]["contents"].lower()
    assert "do not claim that you have authority" in user_prompt
    assert "do not invent missing information" in user_prompt
    assert "deterministic application rules" in user_prompt


# ---------------------------------------------------------------------------
# Request wiring actually sent through the Gemini SDK
# ---------------------------------------------------------------------------

def test_request_wiring_model_config_and_contents():
    calls = []

    def responder():
        return _Response("Gemini reply")

    class Recorder(_RecordingModels):
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return responder()

    with _patched(GEMINI_API_KEY="test-only-dummy", _client=_ClientStub(Recorder(responder))):
        result = ai_service.explain_exception(_TXN)

    assert result["source"] == "llm"
    assert result["text"] == "Gemini reply"
    assert len(calls) == 1
    assert calls[0]["model"] == ai_service.GEMINI_MODEL
    cfg = calls[0]["config"]
    assert cfg.system_instruction == ai_service.SYSTEM_PROMPT
    assert cfg.max_output_tokens == ai_service.REQUEST_MAX_TOKENS
    assert _TXN["transaction_id"] in calls[0]["contents"]
    # Grounded decision context travels with the request.
    assert "required_threshold" in calls[0]["contents"]


def test_timeout_is_bounded():
    assert 0 < ai_service.REQUEST_TIMEOUT_MS <= 30000


# ---------------------------------------------------------------------------
# Failure handling: every failure mode degrades to the deterministic template
# ---------------------------------------------------------------------------

def test_missing_key_uses_deterministic_fallback():
    with _patched(GEMINI_API_KEY="", _client=None):
        explanation = ai_service.explain_exception(_TXN)
        recommendation = ai_service.recommend_resolution(_TXN)
    assert explanation["source"] == "fallback"
    assert _TXN["transaction_id"] in explanation["text"]
    assert recommendation["source"] == "fallback"
    assert recommendation["text"]


def test_client_error_falls_back_without_leaking_secrets():
    def boom(**kwargs):
        raise RuntimeError("401 unauthorized key=SKRET-SECRET-VALUE")

    with _patched(GEMINI_API_KEY="test-only-dummy", _client=_ClientStub(_RecordingModels(boom))):
        result = ai_service.explain_exception(_TXN)
    assert result["source"] == "fallback"
    assert "SECRET" not in result["text"]
    assert "unauthorized" not in result["text"].lower()


def test_malformed_response_falls_back():
    with _patched(GEMINI_API_KEY="test-only-dummy",
                  _client=_ClientStub(_RecordingModels(_BrokenTextResponse))):
        result = ai_service.explain_exception(_TXN)
    assert result["source"] == "fallback"


def test_empty_text_falls_back():
    with _patched(GEMINI_API_KEY="test-only-dummy",
                  _client=_ClientStub(_RecordingModels(lambda: _Response("   ")))):
        result = ai_service.recommend_resolution(_TXN)
    assert result["source"] == "fallback"


# ---------------------------------------------------------------------------
# Decision independence: AI failure leaves transaction data untouched
# ---------------------------------------------------------------------------

_SEEDED = False


def _ensure_seeded():
    global _SEEDED
    if _SEEDED:
        return
    from database import get_db, init_db
    from services import exception_service
    try:
        with get_db() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM transactions").fetchone()
        empty = row["c"] == 0
    except sqlite3.OperationalError:
        empty = True
    if empty:
        init_db(reset=True)
        exception_service.seed_database(reset=True)
    _SEEDED = True


def test_ai_failure_does_not_change_deterministic_decision():
    _ensure_seeded()
    from services import exception_service

    before = exception_service.get_transaction("TXN-1042")
    assert before is not None

    def boom(**kwargs):
        raise ConnectionError("simulated outage during demo")

    with _patched(GEMINI_API_KEY="", _client=None):
        ai_service.explain_exception(before)
        ai_service.recommend_resolution(before)
        ai_service.answer_chat("why was TXN-1042 flagged?", [before])

    after = exception_service.get_transaction("TXN-1042")
    assert before == after


if __name__ == "__main__":
    failures = 0
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL {name}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    sys.exit(1 if failures else 0)
