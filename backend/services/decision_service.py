"""
Every function in this file is 100% deterministic -- no LLM call happens
here. This is intentional: business-critical decisions (risk, confidence,
auto-resolve vs. human review) must be reproducible, testable and
explainable without depending on a model's mood. See README "Design
Tradeoff" for the reasoning.
"""
from constants import (
    EXC_PRICE_MISMATCH, EXC_QUANTITY_MISMATCH, EXC_TAX_MISMATCH,
    EXC_DUPLICATE, EXC_HIGH_VALUE, EXC_UNUSUAL_VARIANCE, EXC_NONE,
    CLEAR_EXCEPTION_TYPES, AMBIGUOUS_EXCEPTION_TYPES,
    RISK_LOW, RISK_MEDIUM, RISK_HIGH,
    HIGH_VALUE_AMOUNT_THRESHOLD, PRICE_VARIANCE_TRIGGER_PCT,
    UNUSUAL_VARIANCE_PCT, TAX_VARIANCE_TOLERANCE_PCT,
    STATUS_AUTO_RESOLVED, STATUS_HUMAN_REVIEW, STATUS_ESCALATED, STATUS_NONE,
    CONFIDENCE_THRESHOLDS, ESCALATION_CONFIDENCE_FLOOR,
)


def compute_variance_pct(expected: float, actual: float) -> float:
    if expected == 0:
        return 0.0 if actual == 0 else 100.0
    return abs(actual - expected) / abs(expected) * 100.0


def detect_exception(txn: dict, is_duplicate: bool) -> str:
    """Returns the single most relevant exception type for a transaction.
    Priority order matters: a duplicate or a high-value transaction is
    flagged even if the amount also happens to match exactly, etc.
    """
    variance_pct = compute_variance_pct(txn["expected_amount"], txn["actual_amount"])
    qty_mismatch = txn["actual_quantity"] != txn["expected_quantity"]
    expected_tax = txn["expected_tax"]
    tax_variance_pct = compute_variance_pct(expected_tax, txn["actual_tax"])
    tax_mismatch = tax_variance_pct > TAX_VARIANCE_TOLERANCE_PCT

    if is_duplicate:
        return EXC_DUPLICATE
    if txn["actual_amount"] > HIGH_VALUE_AMOUNT_THRESHOLD:
        return EXC_HIGH_VALUE
    if variance_pct > UNUSUAL_VARIANCE_PCT:
        return EXC_UNUSUAL_VARIANCE
    if variance_pct > PRICE_VARIANCE_TRIGGER_PCT:
        return EXC_PRICE_MISMATCH
    if qty_mismatch:
        return EXC_QUANTITY_MISMATCH
    if tax_mismatch:
        return EXC_TAX_MISMATCH
    return EXC_NONE


def classify_risk(exception_type: str, variance_pct: float, actual_amount: float) -> str | None:
    if exception_type == EXC_NONE:
        return None
    is_duplicate = exception_type == EXC_DUPLICATE
    if actual_amount > HIGH_VALUE_AMOUNT_THRESHOLD or is_duplicate or variance_pct > 30:
        return RISK_HIGH
    if (5 <= variance_pct <= 30) or exception_type in (EXC_QUANTITY_MISMATCH, EXC_TAX_MISMATCH):
        return RISK_MEDIUM
    return RISK_LOW


def calculate_confidence(exception_type: str, risk_level: str | None, variance_pct: float) -> float | None:
    """
    Formula (deterministic, explainable):

        base = 90
        + 6   if exception type is a "clean" signal (price/qty/tax/high-value)
        - 12  if exception type is inherently ambiguous (duplicate/unusual variance)
        - 8   if risk is HIGH,  -3 if MEDIUM,  +0 if LOW
        + 8   if variance < 1%   (near-exact match, very confident)
        + 4   if variance < 5%
        - 6   if variance > 25%  (large, harder-to-explain gap)

        clamped to [50, 99]
    """
    if exception_type == EXC_NONE or risk_level is None:
        return None

    score = 90.0
    if exception_type in CLEAR_EXCEPTION_TYPES:
        score += 6
    if exception_type in AMBIGUOUS_EXCEPTION_TYPES:
        score -= 12

    if risk_level == RISK_HIGH:
        score -= 8
    elif risk_level == RISK_MEDIUM:
        score -= 3

    if variance_pct < 1:
        score += 8
    elif variance_pct < 5:
        score += 4
    elif variance_pct > 25:
        score -= 6

    return max(50.0, min(99.0, round(score, 1)))


def decide_status(exception_type: str, risk_level: str | None, confidence: float | None) -> str:
    """
    The core "Risk-Aware Human-in-the-Loop" decision engine.

    IF no exception                        -> NONE (never enters the queue)
    IF confidence is very low (< 65)        -> ESCALATED (too uncertain to route normally)
    IF risk is HIGH                         -> HUMAN_REVIEW (always, regardless of confidence)
    IF confidence >= threshold for its risk -> AUTO_RESOLVED
    ELSE                                    -> HUMAN_REVIEW
    """
    if exception_type == EXC_NONE or risk_level is None:
        return STATUS_NONE

    if confidence is not None and confidence < ESCALATION_CONFIDENCE_FLOOR:
        return STATUS_ESCALATED

    if risk_level == RISK_HIGH:
        return STATUS_HUMAN_REVIEW

    threshold = CONFIDENCE_THRESHOLDS[risk_level]
    if confidence is not None and confidence >= threshold:
        return STATUS_AUTO_RESOLVED

    return STATUS_HUMAN_REVIEW


def explain_decision(exception_type: str, risk_level: str | None, confidence: float | None, status: str) -> dict:
    """
    Deterministic, auditable explanation of WHY a transaction has its
    status. Mirrors decide_status() rule-for-rule (same branch order) and
    exposes the applicable confidence threshold plus a plain-language
    reason. Never calls the LLM -- this is computed purely from stored,
    deterministic fields so reviewers can see exactly which business rule
    fired.

    Returns:
        {
            "required_threshold": auto-resolution confidence threshold for
                                  the risk level (None when not an exception),
            "threshold_passed":   whether confidence met that threshold,
            "decision_reason":    which rule produced the outcome,
        }
    """
    if exception_type == EXC_NONE or risk_level is None or status == STATUS_NONE:
        return {
            "required_threshold": None,
            "threshold_passed": None,
            "decision_reason": "Not an exception -- never entered the review queue.",
        }

    threshold = CONFIDENCE_THRESHOLDS[risk_level]
    passed = confidence is not None and confidence >= threshold
    conf_str = "?" if confidence is None else f"{round(confidence, 1):g}"

    # Branches below mirror decide_status() in the same order.
    if confidence is not None and confidence < ESCALATION_CONFIDENCE_FLOOR:
        return {
            "required_threshold": threshold,
            "threshold_passed": False,
            "decision_reason": (
                f"Confidence {conf_str}% is below the {ESCALATION_CONFIDENCE_FLOOR:g}% minimum "
                f"required for safe review resolution, so the transaction was escalated."
            ),
        }

    if risk_level == RISK_HIGH:
        suffix = " Risk policy overrides confidence." if passed else ""
        return {
            "required_threshold": threshold,
            "threshold_passed": passed,
            "decision_reason": (
                f"High-risk transactions require human authorization regardless of confidence "
                f"({conf_str}% vs the {threshold:g}% reference threshold).{suffix}"
            ),
        }

    if passed:
        return {
            "required_threshold": threshold,
            "threshold_passed": True,
            "decision_reason": (
                f"Confidence {conf_str}% satisfies the {risk_level}-risk auto-resolution threshold "
                f"of {threshold:g}%, so the transaction was automatically resolved."
            ),
        }

    return {
        "required_threshold": threshold,
        "threshold_passed": False,
        "decision_reason": (
            f"Confidence {conf_str}% is below the {risk_level}-risk auto-resolution threshold "
            f"of {threshold:g}%, so human review is required."
        ),
    }


def evaluate_transaction(txn: dict, is_duplicate: bool) -> dict:
    """Runs the full deterministic pipeline for one transaction and
    returns all derived fields as a dict, ready to be persisted."""
    exception_type = detect_exception(txn, is_duplicate)
    variance_pct = compute_variance_pct(txn["expected_amount"], txn["actual_amount"])
    risk_level = classify_risk(exception_type, variance_pct, txn["actual_amount"])
    confidence = calculate_confidence(exception_type, risk_level, variance_pct)
    status = decide_status(exception_type, risk_level, confidence)
    return {
        "exception_type": exception_type,
        "risk_level": risk_level,
        "confidence": confidence,
        "variance_pct": round(variance_pct, 2),
        "status": status,
    }
