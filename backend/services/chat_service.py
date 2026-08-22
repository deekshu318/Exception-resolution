"""
Deliberately NOT a free-form natural-language-to-SQL agent (see README /
brief section 16). Instead this is simple, reliable structured query
handling for a handful of supported question shapes:

  - "Why was TXN-1042 flagged?"          -> explanation for that transaction
  - "Why wasn't TXN-1042 auto resolved?" -> explanation for that transaction
  - "What resolution do you recommend for TXN-1042?" -> recommendation
  - "Show high-risk exceptions"          -> filtered list
  - "Show unresolved exceptions above $1000" -> filtered list

Anything else still gets a best-effort answer: we try to find a mentioned
transaction ID or amount/risk filter, and otherwise return a helpful
"here's what I can answer" message instead of guessing.
"""
import re
from services import exception_service, ai_service

TXN_ID_RE = re.compile(r"TXN-\d{3,6}[A-Z]?", re.IGNORECASE)
AMOUNT_RE = re.compile(r"\$?\s?([0-9][0-9,]*(?:\.[0-9]+)?)")


def _extract_txn_id(question: str) -> str | None:
    m = TXN_ID_RE.search(question)
    return m.group(0).upper() if m else None


def _extract_min_amount(question: str) -> float | None:
    if "above" not in question.lower() and "over" not in question.lower() and ">" not in question:
        return None
    m = AMOUNT_RE.search(question)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _extract_risk(question: str) -> str | None:
    q = question.lower()
    if "high risk" in q or "high-risk" in q:
        return "HIGH"
    if "medium risk" in q or "medium-risk" in q:
        return "MEDIUM"
    if "low risk" in q or "low-risk" in q:
        return "LOW"
    return None


def _extract_status(question: str) -> list[str] | None:
    """Map status wording in the question to one or more statuses.

    The generic term "unresolved" spans every non-final state:
    HUMAN_REVIEW + ESCALATED. Naming a specific status returns only that
    one. Plain "resolved" maps to the finalized states. Note: "unresolved"
    contains the substring "resolve(d)", so it must be checked first.
    """
    q = question.lower()
    if "unresolved" in q:
        return ["HUMAN_REVIEW", "ESCALATED"]
    statuses: list[str] = []
    if "human review" in q or "needs review" in q or "pending" in q:
        statuses.append("HUMAN_REVIEW")
    if "auto" in q and "resolv" in q:
        statuses.append("AUTO_RESOLVED")
    elif "resolv" in q:
        # finalized states only, matching the app's finalization semantics
        statuses.extend(["RESOLVED", "REJECTED", "OVERRIDDEN", "AUTO_RESOLVED"])
    if "escalat" in q:
        statuses.append("ESCALATED")
    return list(dict.fromkeys(statuses)) or None


def handle_question(question: str) -> dict:
    q = question.strip()
    if not q:
        return {"text": "Please type a question -- e.g. \"Why was TXN-1042 flagged?\"", "source": "fallback"}

    txn_id = _extract_txn_id(q)
    ql = q.lower()

    if txn_id:
        txn = exception_service.get_transaction(txn_id)
        if not txn:
            return {"text": f"I couldn't find a transaction with ID {txn_id}.", "source": "fallback"}
        if "recommend" in ql or "resolution" in ql or "what should" in ql:
            return ai_service.recommend_resolution(txn)
        # default: treat as an explanation question ("why flagged" / "why wasn't it auto resolved" / anything else)
        return ai_service.explain_exception(txn)

    # No specific transaction mentioned -> treat as a filtered list query
    risk = _extract_risk(q)
    status = _extract_status(q)
    min_amount = _extract_min_amount(q)

    if risk or status or min_amount is not None:
        # Structured filter queries are answered deterministically, always --
        # even when an LLM key is configured. Filter results must be stable,
        # fast and never invented (README section 16).
        matches = exception_service.list_exceptions(status=status, risk=risk, min_amount=min_amount)
        return {"text": ai_service.format_transaction_list(matches), "source": "deterministic"}

    return ai_service.answer_chat(q, [])
