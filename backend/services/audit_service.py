from datetime import datetime, timedelta
from database import get_db
from constants import STATUS_AUTO_RESOLVED, STATUS_HUMAN_REVIEW, STATUS_ESCALATED


def add_event(transaction_id: str, event: str, timestamp: str | None = None):
    ts = timestamp or datetime.utcnow().isoformat()
    with get_db() as conn:
        conn.execute(
            "INSERT INTO audit_logs (transaction_id, timestamp, event) VALUES (?,?,?)",
            (transaction_id, ts, event),
        )


def _offset(base_iso: str, minutes: int) -> str:
    return (datetime.fromisoformat(base_iso) + timedelta(minutes=minutes)).isoformat()


def log_seed_events(conn, transaction_id: str, created_at: str, derived: dict):
    """Writes the deterministic pipeline trail at seed time, so every
    transaction has a believable audit history from the moment it's created."""
    events = [
        (0, "Exception detected"),
    ]
    if derived["exception_type"] != "NONE":
        events.append((0, f"Risk classified as {derived['risk_level']}"))
        events.append((0, f"Confidence calculated: {derived['confidence']}%"))

        if derived["status"] == STATUS_AUTO_RESOLVED:
            events.append((0, "Threshold requirement satisfied"))
            events.append((0, "Automatically resolved"))
        elif derived["status"] == STATUS_HUMAN_REVIEW:
            events.append((0, "Confidence/risk policy requires human review"))
        elif derived["status"] == STATUS_ESCALATED:
            events.append((0, "Confidence too low for routine review -- escalated"))

    for offset_min, text in events:
        conn.execute(
            "INSERT INTO audit_logs (transaction_id, timestamp, event) VALUES (?,?,?)",
            (transaction_id, _offset(created_at, offset_min), text),
        )


def get_trail(transaction_id: str):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT timestamp, event FROM audit_logs WHERE transaction_id = ? ORDER BY timestamp ASC, id ASC",
            (transaction_id,),
        ).fetchall()
        return [dict(r) for r in rows]
