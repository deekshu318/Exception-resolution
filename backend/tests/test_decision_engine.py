"""Focused tests for the deterministic decision engine.

Covers the critical business branches:
    normal            -> no exception
    low risk + high confidence   -> AUTO_RESOLVED
    medium + low confidence      -> HUMAN_REVIEW
    high risk (any confidence)   -> HUMAN_REVIEW
    very uncertain               -> ESCALATED
    duplicate / high-value       -> detected, routed per policy

Thresholds and statuses are imported from constants.py -- the tests assert
observable business behavior, not magic numbers. The demo-case scenarios
mirror data_generator.TXN-1042..1045 source fields so they hold regardless
of the database.

Run with pytest from the repo root (`pytest`) or directly:
    py -3 tests/test_decision_engine.py   (from the backend directory)
"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from constants import (
    EXC_NONE, EXC_DUPLICATE, EXC_HIGH_VALUE,
    RISK_LOW, RISK_MEDIUM, RISK_HIGH,
    STATUS_NONE, STATUS_AUTO_RESOLVED, STATUS_HUMAN_REVIEW, STATUS_ESCALATED,
    CONFIDENCE_THRESHOLDS, ESCALATION_CONFIDENCE_FLOOR, HIGH_VALUE_AMOUNT_THRESHOLD,
)
from services.decision_service import (
    compute_variance_pct, detect_exception, classify_risk,
    calculate_confidence, decide_status, evaluate_transaction,
)


def _txn(**overrides):
    """A plain, in-policy transaction (source fields only)."""
    base = {
        "vendor": "Test Vendor",
        "transaction_date": "2026-06-01",
        "category": "Office Supplies",
        "expected_amount": 1000.00,
        "actual_amount": 1000.00,
        "expected_quantity": 5,
        "actual_quantity": 5,
        "expected_tax": 80.00,
        "actual_tax": 80.00,
    }
    base.update(overrides)
    return base


def _pipeline(txn, is_duplicate=False):
    """Runs the full engine exactly as seeding does; returns derived fields."""
    return evaluate_transaction(txn, is_duplicate=is_duplicate)


# ---------------------------------------------------------------------------
# TEST 1 -- normal transaction: never enters the queue
# ---------------------------------------------------------------------------

def test_normal_transaction_is_not_an_exception():
    txn = _txn()
    derived = _pipeline(txn)
    assert derived["exception_type"] == EXC_NONE
    assert derived["risk_level"] is None
    assert derived["confidence"] is None
    assert derived["status"] == STATUS_NONE


# ---------------------------------------------------------------------------
# TEST 2 -- low risk + sufficient confidence -> AUTO_RESOLVED (TXN-1043 shape)
# ---------------------------------------------------------------------------

def test_low_risk_high_confidence_auto_resolves():
    # TXN-1043 source scenario: $100 expected vs $102 actual (~2% variance).
    txn = _txn(expected_amount=100.00, actual_amount=102.00,
               expected_tax=8.00, actual_tax=8.16)
    derived = _pipeline(txn)

    assert derived["risk_level"] == RISK_LOW
    assert derived["confidence"] >= CONFIDENCE_THRESHOLDS[RISK_LOW]
    assert derived["status"] == STATUS_AUTO_RESOLVED


# ---------------------------------------------------------------------------
# TEST 3 -- medium risk + insufficient confidence -> HUMAN_REVIEW (TXN-1042)
# ---------------------------------------------------------------------------

def test_medium_risk_insufficient_confidence_goes_to_human_review():
    # TXN-1042 source scenario: $4500 expected vs $4850 actual (~7.8% variance).
    txn = _txn(expected_amount=4500.00, actual_amount=4850.00,
               expected_tax=360.00, actual_tax=360.00)
    derived = _pipeline(txn)

    assert derived["risk_level"] == RISK_MEDIUM
    assert derived["confidence"] < CONFIDENCE_THRESHOLDS[RISK_MEDIUM]
    assert derived["status"] == STATUS_HUMAN_REVIEW


# ---------------------------------------------------------------------------
# TEST 4 -- HIGH risk always requires human authorization (TXN-1044)
# ---------------------------------------------------------------------------

def test_high_risk_requires_human_review_even_with_maximum_confidence():
    # Confidence above EVERY configured threshold must still not auto-resolve.
    best_possible = max(CONFIDENCE_THRESHOLDS.values())
    status = decide_status(EXC_HIGH_VALUE, RISK_HIGH, best_possible)
    assert status == STATUS_HUMAN_REVIEW


# ---------------------------------------------------------------------------
# TEST 5 -- very uncertain -> ESCALATED (TXN-1045 shape)
# ---------------------------------------------------------------------------

def test_very_uncertain_transaction_is_escalated():
    below_floor = ESCALATION_CONFIDENCE_FLOOR - 1
    status = decide_status("UNUSUAL_VARIANCE", RISK_HIGH, below_floor)
    assert status == STATUS_ESCALATED

    # Escalation binds before any auto-resolution threshold could.
    assert ESCALATION_CONFIDENCE_FLOOR < min(CONFIDENCE_THRESHOLDS.values())


# ---------------------------------------------------------------------------
# TEST 6 -- duplicate transactions
# ---------------------------------------------------------------------------

def test_duplicate_transaction_detected_and_routed_by_policy():
    txn = _txn()  # amounts match perfectly; only the duplicate flag triggers
    derived = _pipeline(txn, is_duplicate=True)

    assert derived["exception_type"] == EXC_DUPLICATE
    assert derived["status"] in (STATUS_HUMAN_REVIEW, STATUS_ESCALATED)


# ---------------------------------------------------------------------------
# TEST 7 -- high-value transactions
# ---------------------------------------------------------------------------

def test_high_value_transaction_detected_and_routed_by_policy():
    amount = HIGH_VALUE_AMOUNT_THRESHOLD + 500.00
    txn = _txn(expected_amount=amount, actual_amount=amount,
               expected_tax=round(amount * 0.08, 2), actual_tax=round(amount * 0.08, 2))
    derived = _pipeline(txn)

    assert derived["exception_type"] == EXC_HIGH_VALUE
    assert derived["status"] in (STATUS_HUMAN_REVIEW, STATUS_ESCALATED)


# ---------------------------------------------------------------------------
# Threshold boundaries (uses configured values, no hardcoded numbers)
# ---------------------------------------------------------------------------

def test_confidence_exactly_at_threshold_auto_resolves():
    for risk in (RISK_LOW, RISK_MEDIUM):
        status = decide_status("PRICE_MISMATCH", risk, CONFIDENCE_THRESHOLDS[risk])
        assert status == STATUS_AUTO_RESOLVED


def test_confidence_just_below_threshold_does_not_auto_resolve():
    for risk in (RISK_LOW, RISK_MEDIUM):
        status = decide_status("PRICE_MISMATCH", risk, CONFIDENCE_THRESHOLDS[risk] - 0.1)
        assert status == STATUS_HUMAN_REVIEW


# ---------------------------------------------------------------------------
# Determinism: identical input must yield identical output
# ---------------------------------------------------------------------------

def test_engine_is_deterministic():
    txn = _txn(expected_amount=4500.00, actual_amount=4850.00)
    first = _pipeline(txn)
    second = _pipeline(txn)
    assert first == second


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
