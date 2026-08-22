from collections import defaultdict
from datetime import datetime, timedelta

from database import get_db
from data_generator import generate_dataset
from services import decision_service, audit_service
from constants import EXC_NONE, STATUS_NONE


def _find_duplicate_ids(transactions: list[dict]) -> set[str]:
    """Two (or more) transactions with the same vendor + date + amount are
    treated as duplicates of each other."""
    groups = defaultdict(list)
    for t in transactions:
        key = (t["vendor"], t["transaction_date"], round(t["actual_amount"], 2))
        groups[key].append(t["transaction_id"])

    duplicate_ids = set()
    for ids in groups.values():
        if len(ids) > 1:
            duplicate_ids.update(ids)
    return duplicate_ids


def seed_database(reset: bool = False):
    from database import init_db
    init_db(reset=reset)

    with get_db() as conn:
        existing = conn.execute("SELECT COUNT(*) AS c FROM transactions").fetchone()["c"]
        if existing > 0 and not reset:
            return  # already seeded

    transactions = generate_dataset()
    duplicate_ids = _find_duplicate_ids(transactions)

    with get_db() as conn:
        for txn in transactions:
            is_dup = txn["transaction_id"] in duplicate_ids
            derived = decision_service.evaluate_transaction(txn, is_duplicate=is_dup)

            now = txn["created_at"]
            conn.execute(
                """
                INSERT INTO transactions (
                    transaction_id, vendor, transaction_date, category,
                    expected_amount, actual_amount, expected_quantity, actual_quantity,
                    expected_tax, actual_tax,
                    exception_type, risk_level, confidence, variance_pct, status, resolution,
                    created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    txn["transaction_id"], txn["vendor"], txn["transaction_date"], txn["category"],
                    txn["expected_amount"], txn["actual_amount"], txn["expected_quantity"], txn["actual_quantity"],
                    txn["expected_tax"], txn["actual_tax"],
                    derived["exception_type"], derived["risk_level"], derived["confidence"],
                    derived["variance_pct"], derived["status"], None,
                    now, now,
                ),
            )
            audit_service.log_seed_events(conn, txn["transaction_id"], now, derived)


def list_exceptions(status: str | list[str] | None = None, risk: str | None = None, min_amount: float | None = None):
    query = "SELECT * FROM transactions WHERE exception_type != ?"
    params: list = [EXC_NONE]
    if status:
        if isinstance(status, (list, tuple)):
            placeholders = ", ".join("?" for _ in status)
            query += f" AND status IN ({placeholders})"
            params.extend(status)
        else:
            query += " AND status = ?"
            params.append(status)
    if risk:
        query += " AND risk_level = ?"
        params.append(risk)
    if min_amount is not None:
        query += " AND actual_amount >= ?"
        params.append(min_amount)
    query += " ORDER BY created_at DESC"

    with get_db() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_transaction(transaction_id: str):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM transactions WHERE transaction_id = ?", (transaction_id,)
        ).fetchone()
        return dict(row) if row else None


def get_dashboard_summary():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT status, risk_level, COUNT(*) as c FROM transactions WHERE exception_type != ? GROUP BY status, risk_level",
            (EXC_NONE,),
        ).fetchall()

    summary = {
        "total_exceptions": 0,
        "pending_review": 0,   # HUMAN_REVIEW + ESCALATED
        "auto_resolved": 0,
        "human_resolved": 0,   # RESOLVED + REJECTED + OVERRIDDEN (all human-finalized)
        "high_risk": 0,
    }
    for r in rows:
        summary["total_exceptions"] += r["c"]
        if r["status"] in ("HUMAN_REVIEW", "ESCALATED"):
            summary["pending_review"] += r["c"]
        if r["status"] == "AUTO_RESOLVED":
            summary["auto_resolved"] += r["c"]
        if r["status"] in ("RESOLVED", "REJECTED", "OVERRIDDEN"):
            summary["human_resolved"] += r["c"]
        if r["risk_level"] == "HIGH":
            summary["high_risk"] += r["c"]
    return summary


def update_status(transaction_id: str, new_status: str, resolution: str | None):
    now = datetime.utcnow().isoformat()
    with get_db() as conn:
        conn.execute(
            "UPDATE transactions SET status = ?, resolution = ?, updated_at = ? WHERE transaction_id = ?",
            (new_status, resolution, now, transaction_id),
        )
    return now
