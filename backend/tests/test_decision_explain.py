"""Focused tests for the deterministic decision explainer.

Runnable with pytest, or directly:  python tests/test_decision_explain.py
(from the backend directory).

Verifies that confidence / required threshold / risk / status always
resolve to the correct deterministic reason, including demo cases
TXN-1042..1045.
"""
import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import database  # noqa: E402

_TMP_DB = os.path.join(tempfile.gettempdir(), "workbench_test_decision.db")
if os.path.exists(_TMP_DB):
    os.remove(_TMP_DB)
database.DB_PATH = _TMP_DB

from constants import (  # noqa: E402
    CONFIDENCE_THRESHOLDS, ESCALATION_CONFIDENCE_FLOOR,
    STATUS_AUTO_RESOLVED, STATUS_HUMAN_REVIEW, STATUS_ESCALATED,
)
from database import init_db  # noqa: E402
from services import exception_service, decision_service  # noqa: E402


def test_medium_below_threshold():
    info = decision_service.explain_decision("PRICE_MISMATCH", "MEDIUM", 93.0, STATUS_HUMAN_REVIEW)
    assert info["required_threshold"] == CONFIDENCE_THRESHOLDS["MEDIUM"] == 95.0
    assert info["threshold_passed"] is False
    assert "below" in info["decision_reason"] and "95" in info["decision_reason"]
    assert "human review is required" in info["decision_reason"]


def test_low_auto_resolved():
    info = decision_service.explain_decision("PRICE_MISMATCH", "LOW", 99.0, STATUS_AUTO_RESOLVED)
    assert info["required_threshold"] == 90.0
    assert info["threshold_passed"] is True
    assert "satisfies" in info["decision_reason"] and "automatically resolved" in info["decision_reason"]


def test_high_risk_overrides_confidence():
    info = decision_service.explain_decision("HIGH_VALUE_TRANSACTION", "HIGH", 99.0, STATUS_HUMAN_REVIEW)
    assert info["required_threshold"] == 98.0
    assert info["threshold_passed"] is True
    assert "human authorization" in info["decision_reason"]
    assert "Risk policy overrides confidence" in info["decision_reason"]


def test_high_risk_below_reference_threshold():
    info = decision_service.explain_decision("HIGH_VALUE_TRANSACTION", "HIGH", 96.0, STATUS_HUMAN_REVIEW)
    assert info["threshold_passed"] is False
    assert "human authorization" in info["decision_reason"]


def test_escalated_below_floor():
    info = decision_service.explain_decision("UNUSUAL_VARIANCE", "HIGH", 64.0, STATUS_ESCALATED)
    assert "escalated" in info["decision_reason"]
    assert f"{ESCALATION_CONFIDENCE_FLOOR:g}" in info["decision_reason"]


def test_not_an_exception():
    info = decision_service.explain_decision("NONE", None, None, "NONE")
    assert info["required_threshold"] is None and info["threshold_passed"] is None


def _seed():
    init_db(reset=True)
    exception_service.seed_database(reset=True)


def _explain(txn_id):
    txn = exception_service.get_transaction(txn_id)
    assert txn is not None, f"{txn_id} missing from dataset"
    return txn, decision_service.explain_decision(
        txn["exception_type"], txn["risk_level"], txn["confidence"], txn["status"]
    )


def test_demo_case_txn_1042():
    txn, info = _explain("TXN-1042")
    assert txn["status"] == STATUS_HUMAN_REVIEW and txn["risk_level"] == "MEDIUM"
    assert info["threshold_passed"] is False
    assert "human review is required" in info["decision_reason"]


def test_demo_case_txn_1043():
    txn, info = _explain("TXN-1043")
    assert txn["status"] == STATUS_AUTO_RESOLVED and txn["risk_level"] == "LOW"
    assert info["threshold_passed"] is True
    assert "automatically resolved" in info["decision_reason"]


def test_demo_case_txn_1044():
    txn, info = _explain("TXN-1044")
    assert txn["status"] == STATUS_HUMAN_REVIEW and txn["risk_level"] == "HIGH"
    assert "human authorization" in info["decision_reason"]


def test_demo_case_txn_1045():
    txn, info = _explain("TXN-1045")
    assert txn["status"] == STATUS_ESCALATED
    assert "escalated" in info["decision_reason"]


def test_explanation_consistent_with_status_for_all_rows():
    for txn in exception_service.list_exceptions():
        info = decision_service.explain_decision(
            txn["exception_type"], txn["risk_level"], txn["confidence"], txn["status"]
        )
        reason = info["decision_reason"]
        if txn["status"] == STATUS_AUTO_RESOLVED:
            assert info["threshold_passed"] is True and "automatically resolved" in reason, txn["transaction_id"]
        elif txn["status"] == STATUS_ESCALATED:
            assert "escalated" in reason, txn["transaction_id"]
        elif txn["status"] == STATUS_HUMAN_REVIEW and txn["risk_level"] == "HIGH":
            assert "human authorization" in reason, txn["transaction_id"]
        elif txn["status"] == STATUS_HUMAN_REVIEW:
            assert info["threshold_passed"] is False and "human review is required" in reason, txn["transaction_id"]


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
