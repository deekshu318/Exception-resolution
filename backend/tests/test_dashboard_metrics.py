"""Focused tests for dashboard status metrics.

Verifies that get_dashboard_summary() reconciles exactly with the
underlying transaction statuses, including that REJECTED transactions
are counted under human_resolved.

Runnable with pytest, or directly:  python tests/test_dashboard_metrics.py
(from the backend directory).
"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import init_db  # noqa: E402
from services import exception_service  # noqa: E402

PENDING_STATUSES = ("HUMAN_REVIEW", "ESCALATED")
HUMAN_FINAL_STATUSES = ("RESOLVED", "REJECTED", "OVERRIDDEN")


def _independent_counts():
    """Group every exception by status/risk independently of the SQL GROUP BY."""
    rows = exception_service.list_exceptions()
    counts = {"total": len(rows), "pending": 0, "auto": 0, "human": 0, "high_risk": 0}
    for r in rows:
        if r["status"] in PENDING_STATUSES:
            counts["pending"] += 1
        elif r["status"] == "AUTO_RESOLVED":
            counts["auto"] += 1
        elif r["status"] in HUMAN_FINAL_STATUSES:
            counts["human"] += 1
        if r["risk_level"] == "HIGH":
            counts["high_risk"] += 1
    return counts


def test_summary_reconciles_with_transaction_statuses():
    counts = _independent_counts()
    s = exception_service.get_dashboard_summary()

    assert s["total_exceptions"] == counts["total"]
    assert s["pending_review"] == counts["pending"]
    assert s["auto_resolved"] == counts["auto"]
    assert s["human_resolved"] == counts["human"]
    assert s["high_risk"] == counts["high_risk"]


def test_metrics_form_a_complete_partition():
    """Every exception falls into exactly one of pending/auto/human."""
    s = exception_service.get_dashboard_summary()
    assert s["pending_review"] + s["auto_resolved"] + s["human_resolved"] == s["total_exceptions"]


def test_no_finalized_state_leaks_into_pending():
    rows = exception_service.list_exceptions()
    pending_ids = [r["transaction_id"] for r in rows if r["status"] in PENDING_STATUSES]
    finalized_ids = [r["transaction_id"] for r in rows if r["status"] in HUMAN_FINAL_STATUSES + ("AUTO_RESOLVED",)]
    assert not (set(pending_ids) & set(finalized_ids))
    assert len(pending_ids) == exception_service.get_dashboard_summary()["pending_review"]


def test_rejected_transactions_count_as_human_finalized():
    """A REJECTED transaction must appear under human_resolved, nowhere else."""
    victim = next(r for r in exception_service.list_exceptions(status="HUMAN_REVIEW"))
    original_status, original_resolution = victim["status"], victim["resolution"]

    try:
        exception_service.update_status(victim["transaction_id"], "REJECTED", "Rejected -- test")
        before = _independent_counts()
        s = exception_service.get_dashboard_summary()

        assert s["total_exceptions"] == before["total"]
        assert s["pending_review"] == before["pending"]          # one fewer HUMAN_REVIEW
        assert s["auto_resolved"] == before["auto"]
        assert s["human_resolved"] == before["human"]            # ...and it moved here
        assert s["pending_review"] + s["auto_resolved"] + s["human_resolved"] == s["total_exceptions"]
    finally:
        exception_service.update_status(victim["transaction_id"], original_status, original_resolution)

    after = exception_service.get_dashboard_summary()
    restored = _independent_counts()
    assert after["pending_review"] == restored["pending"]
    assert after["human_resolved"] == restored["human"]


if __name__ == "__main__":
    failures = 0
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    init_db(reset=True)
    exception_service.seed_database(reset=True)
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL {name}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    sys.exit(1 if failures else 0)
