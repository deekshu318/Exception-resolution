"""Focused tests for chat status filtering semantics.

Runnable with pytest, or directly:  python tests/test_chat_filters.py
(from the backend directory).

Covers:
  - "unresolved" -> HUMAN_REVIEW + ESCALATED
  - explicit single-status queries
  - amount filter combining with status IN (...)
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Isolate the test database BEFORE importing services.
import database  # noqa: E402

_TMP_DB = os.path.join(tempfile.gettempdir(), "workbench_test_chat.db")
if os.path.exists(_TMP_DB):
    os.remove(_TMP_DB)
database.DB_PATH = _TMP_DB

from database import init_db  # noqa: E402
from services import exception_service, chat_service  # noqa: E402

UNRESOLVED = ["HUMAN_REVIEW", "ESCALATED"]
FINALIZED = ["RESOLVED", "REJECTED", "OVERRIDDEN", "AUTO_RESOLVED"]


def test_unresolved_includes_escalated():
    assert chat_service._extract_status("Show unresolved exceptions") == UNRESOLVED


def test_explicit_human_review_only():
    assert chat_service._extract_status("Show human review exceptions") == ["HUMAN_REVIEW"]


def test_explicit_escalated_only():
    assert chat_service._extract_status("Show escalated exceptions") == ["ESCALATED"]


def test_resolved_maps_to_finalized_states():
    assert chat_service._extract_status("Show resolved exceptions") == FINALIZED


def test_auto_resolved_unchanged():
    assert chat_service._extract_status("Show auto resolved exceptions") == ["AUTO_RESOLVED"]


def test_legacy_synonyms_unchanged():
    assert chat_service._extract_status("Show pending exceptions") == ["HUMAN_REVIEW"]
    assert chat_service._extract_status("What needs review?") == ["HUMAN_REVIEW"]


def test_no_status_words():
    assert chat_service._extract_status("Show high-risk exceptions above $1000") is None


def _seed():
    init_db(reset=True)
    exception_service.seed_database(reset=True)


def test_list_exceptions_accepts_status_list_with_min_amount():
    rows = exception_service.list_exceptions(status=UNRESOLVED, min_amount=1000)
    assert all(r["status"] in UNRESOLVED for r in rows)
    assert all(r["actual_amount"] > 1000 for r in rows)


def test_single_status_string_still_works():
    rows = exception_service.list_exceptions(status="HUMAN_REVIEW")
    assert all(r["status"] == "HUMAN_REVIEW" for r in rows)


def test_end_to_end_unresolved_above_1000():
    result = chat_service.handle_question("Show unresolved exceptions above $1000")
    assert "matching transaction" in result["text"] or "Found" in result["text"]
    # Re-run the exact query the handler builds and verify both conditions.
    rows = exception_service.list_exceptions(status=["HUMAN_REVIEW", "ESCALATED"], min_amount=1000)
    assert all(r["status"] in ("HUMAN_REVIEW", "ESCALATED") and r["actual_amount"] > 1000 for r in rows)


if __name__ == "__main__":
    failures = 0
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    _seed()
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL {name}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    sys.exit(1 if failures else 0)
