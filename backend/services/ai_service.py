"""
The ONLY file in the backend that talks to an LLM.

Provider: Google Gemini, via the official `google-genai` SDK.

Design rules enforced here:
  1. The model is only ever given the actual transaction fields + already
     computed derived fields (exception_type, risk, confidence, threshold,
     status, decision_reason). It is never given free rein to invent facts,
     and it never decides the outcome -- decision_service already decided
     that before this file is even called.
  2. If Gemini is unavailable in any way (missing key, invalid key, network
     error, timeout, rate limit, unavailable model, malformed response) we
     fall back to a deterministic, template-based response built from the
     same grounded data. The rest of the app never depends on the LLM being
     available, and raw provider error details are never exposed.
  3. The API key is read exclusively from the GEMINI_API_KEY environment
     variable and is never logged or embedded in any response.

The frontend NEVER talks to Gemini directly; every AI call is proxied
through FastAPI endpoints that own all prompting and data selection.
"""
import os
import json

from dotenv import load_dotenv
from google import genai
from google.genai import types

from services import decision_service

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
REQUEST_TIMEOUT_MS = 20000   # hard cap so the UI never hangs on the provider
# Thinking models spend part of this budget on internal reasoning before
# answering, so it must be generous or answers get truncated mid-sentence.
REQUEST_MAX_TOKENS = 4096
LLM_TEMPERATURE = 0.2        # low: grounded, factual answers over creativity

_client = None


def _build_client():
    """Returns a Gemini client, or None when no API key is configured."""
    if not GEMINI_API_KEY:
        return None
    return genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
    )


def _get_client():
    global _client
    if _client is None:
        _client = _build_client()
    return _client


def _call_llm(system_prompt: str, user_prompt: str) -> str | None:
    """Returns the model's text response, or None if unavailable/failed."""
    client = _get_client()
    if client is None:
        return None
    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                max_output_tokens=REQUEST_MAX_TOKENS,
                temperature=LLM_TEMPERATURE,
            ),
        )
        text = (response.text or "").strip()
        return text or None
    except Exception as exc:
        # Diagnostic only: type name is safe, never log the key or payloads.
        print(f"[ai_service] Gemini call failed ({type(exc).__name__}); using deterministic fallback.")
        return None


# ---------------------------------------------------------------------------
# Grounding context (the only data the model may reason over)
# ---------------------------------------------------------------------------

def _grounding_context(txn: dict) -> str:
    """The single blob of ground-truth data the model is allowed to reason
    over: source fields plus the deterministic engine's derived fields and
    its threshold/decision explanation."""
    decision = decision_service.explain_decision(
        txn.get("exception_type"), txn.get("risk_level"),
        txn.get("confidence"), txn.get("status"),
    )
    return json.dumps({
        "transaction_id": txn["transaction_id"],
        "vendor": txn["vendor"],
        "date": txn["transaction_date"],
        "category": txn["category"],
        "expected_amount": txn["expected_amount"],
        "actual_amount": txn["actual_amount"],
        "expected_quantity": txn["expected_quantity"],
        "actual_quantity": txn["actual_quantity"],
        "expected_tax": txn["expected_tax"],
        "actual_tax": txn["actual_tax"],
        "variance_pct": txn["variance_pct"],
        "exception_type": txn["exception_type"],
        "risk_level": txn["risk_level"],
        "confidence": txn["confidence"],
        "status": txn["status"],
        "required_threshold": decision["required_threshold"],
        "threshold_passed": decision["threshold_passed"],
        "decision_reason": decision["decision_reason"],
    }, indent=2)


SYSTEM_PROMPT = (
    "You are an operations exception-analysis assistant embedded in a "
    "finance-operations workbench. "
    "Use ONLY the transaction information supplied by the application. "
    "Do not invent contracts, purchase orders, emails, vendor conversations, "
    "policies, historical transactions, business facts, or financial "
    "information. If information is not present, say so plainly instead of "
    "guessing. "
    "Explain why the transaction was flagged using the supplied data. "
    "Do not make the final business decision -- the application's "
    "deterministic decision engine controls transaction resolution. "
    "Never claim that you authorized, approved, rejected, or overrode a "
    "transaction -- authorization is always a human action in this workbench. "
    "Keep responses concise, factual, and suitable for an operations reviewer."
)


# ---------------------------------------------------------------------------
# Fallback templates (deterministic, always available)
# ---------------------------------------------------------------------------

def _fallback_explanation(txn: dict) -> str:
    diff = round(txn["actual_amount"] - txn["expected_amount"], 2)
    lines = [
        f"Transaction {txn['transaction_id']} was flagged as {txn['exception_type'].replace('_', ' ').title()}."
    ]
    if txn["exception_type"] in ("PRICE_MISMATCH", "UNUSUAL_VARIANCE", "HIGH_VALUE_TRANSACTION"):
        lines.append(
            f"The actual amount is ${txn['actual_amount']:,.2f} vs. an expected ${txn['expected_amount']:,.2f}, "
            f"a variance of {txn['variance_pct']}% (${diff:,.2f})."
        )
    if txn["actual_quantity"] != txn["expected_quantity"]:
        lines.append(f"Quantity received was {txn['actual_quantity']} vs. an expected {txn['expected_quantity']}.")
    if txn["actual_tax"] != txn["expected_tax"]:
        lines.append(f"Tax charged was ${txn['actual_tax']:,.2f} vs. an expected {txn['expected_tax']:,.2f}.")
    lines.append(
        f"The system classified this as {txn['risk_level']} risk with {txn['confidence']}% confidence, "
        f"resulting in status {txn['status'].replace('_', ' ').title()}."
    )
    return " ".join(lines)


def _fallback_recommendation(txn: dict) -> str:
    exc = txn["exception_type"]
    if txn["status"] == "AUTO_RESOLVED":
        return "Recommended action: No action needed -- variance is small enough and risk low enough to auto-resolve under policy."
    if exc == "PRICE_MISMATCH":
        return "Recommended action: Request vendor clarification on the price difference before approving payment."
    if exc == "QUANTITY_MISMATCH":
        return "Recommended action: Confirm received quantity against the packing slip and follow up with the vendor on the shortfall/overage."
    if exc == "TAX_MISMATCH":
        return "Recommended action: Verify the applicable tax rate with finance/tax team before approving."
    if exc == "DUPLICATE_TRANSACTION":
        return "Recommended action: Hold payment and confirm with accounts payable whether this is a genuine duplicate entry."
    if exc == "HIGH_VALUE_TRANSACTION":
        return "Recommended action: Route to a senior reviewer for manual approval given the transaction value, per policy."
    if exc == "UNUSUAL_VARIANCE":
        return "Recommended action: Escalate for manual investigation -- the variance is too large to resolve with a routine check."
    return "Recommended action: No exception detected; no action required."


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def explain_exception(txn: dict) -> dict:
    context = _grounding_context(txn)
    prompt = (
        f"Transaction data:\n{context}\n\n"
        "Explain, in plain language grounded only in this data, why this transaction "
        "was flagged as an exception and how the risk/confidence/status were reached."
    )
    text = _call_llm(SYSTEM_PROMPT, prompt)
    if text:
        return {"text": text, "source": "llm"}
    return {"text": _fallback_explanation(txn), "source": "fallback"}


def recommend_resolution(txn: dict) -> dict:
    context = _grounding_context(txn)
    prompt = (
        f"Transaction data:\n{context}\n\n"
        "Based only on the supplied transaction information, provide a concise "
        "recommended next action for the human reviewer, followed by a short reason. "
        "Format:\nRecommendation:\n<action>\nReason:\n<reason>. "
        "Do not claim that you have authority to approve, reject, or resolve the "
        "transaction, and do not invent missing information. The final transaction "
        "decision is controlled by deterministic application rules and/or the human reviewer."
    )
    text = _call_llm(SYSTEM_PROMPT, prompt)
    if text:
        return {"text": text, "source": "llm"}
    return {"text": _fallback_recommendation(txn), "source": "fallback"}


def format_transaction_list(matched_transactions: list[dict]) -> str:
    """Deterministic one-line-per-transaction listing used for structured
    queries. Kept independent of the LLM so filter results are stable."""
    lines = [f"Found {len(matched_transactions)} matching transaction(s):"]
    for t in matched_transactions[:15]:
        lines.append(
            f"- {t['transaction_id']} | {t['vendor']} | ${t['actual_amount']:,.2f} | "
            f"{t['exception_type']} | {t['risk_level']} risk | {t['confidence']}% conf | {t['status']}"
        )
    return "\n".join(lines)


def answer_chat(question: str, matched_transactions: list[dict]) -> dict:
    if not matched_transactions:
        return {
            "text": (
                "I couldn't match that to a transaction or a supported query. Try things like: "
                "\"Why was TXN-1042 flagged?\", \"What resolution do you recommend for TXN-1042?\", "
                "\"Show high-risk exceptions\", or \"Show unresolved exceptions above $1000\"."
            ),
            "source": "fallback",
        }
    context = json.dumps([
        {k: t[k] for k in (
            "transaction_id", "vendor", "actual_amount", "expected_amount",
            "exception_type", "risk_level", "confidence", "status"
        )} for t in matched_transactions[:15]
    ], indent=2)
    prompt = (
        f"Reviewer question: {question}\n\n"
        f"Matched transaction data (this is the complete set you may reference):\n{context}\n\n"
        "Answer the reviewer's question using only this data. If listing transactions, "
        "be concise (one line each)."
    )
    text = _call_llm(SYSTEM_PROMPT, prompt)
    if text:
        return {"text": text, "source": "llm"}
    return {"text": format_transaction_list(matched_transactions), "source": "fallback"}
