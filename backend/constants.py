"""
Central place for every enum-like constant and business rule threshold.
Keeping these in one file makes the deterministic decision logic easy to
audit and explain -- there is exactly one source of truth for "what counts
as risky" or "what confidence is high enough".
"""

# ---- Exception types --------------------------------------------------
EXC_PRICE_MISMATCH = "PRICE_MISMATCH"
EXC_QUANTITY_MISMATCH = "QUANTITY_MISMATCH"
EXC_TAX_MISMATCH = "TAX_MISMATCH"
EXC_DUPLICATE = "DUPLICATE_TRANSACTION"
EXC_HIGH_VALUE = "HIGH_VALUE_TRANSACTION"
EXC_UNUSUAL_VARIANCE = "UNUSUAL_VARIANCE"
EXC_NONE = "NONE"

ALL_EXCEPTION_TYPES = [
    EXC_DUPLICATE,
    EXC_HIGH_VALUE,
    EXC_UNUSUAL_VARIANCE,
    EXC_PRICE_MISMATCH,
    EXC_QUANTITY_MISMATCH,
    EXC_TAX_MISMATCH,
    EXC_NONE,
]

# Exception types whose cause is unambiguous once detected (clean signal)
CLEAR_EXCEPTION_TYPES = {EXC_PRICE_MISMATCH, EXC_QUANTITY_MISMATCH, EXC_TAX_MISMATCH, EXC_HIGH_VALUE}
# Exception types that are inherently harder to resolve automatically
AMBIGUOUS_EXCEPTION_TYPES = {EXC_DUPLICATE, EXC_UNUSUAL_VARIANCE}

# ---- Risk levels --------------------------------------------------------
RISK_LOW = "LOW"
RISK_MEDIUM = "MEDIUM"
RISK_HIGH = "HIGH"

# ---- Statuses -------------------------------------------------------------
STATUS_NONE = "NONE"                 # not an exception, never enters the queue
STATUS_PENDING = "PENDING"           # exception detected, not yet decided (transient)
STATUS_AUTO_RESOLVED = "AUTO_RESOLVED"
STATUS_HUMAN_REVIEW = "HUMAN_REVIEW"
STATUS_ESCALATED = "ESCALATED"
STATUS_RESOLVED = "RESOLVED"         # human approved
STATUS_REJECTED = "REJECTED"         # human rejected
STATUS_OVERRIDDEN = "OVERRIDDEN"     # human overrode the recommendation

# ---- Business rule thresholds --------------------------------------------
HIGH_VALUE_AMOUNT_THRESHOLD = 10000.0          # amount above this => HIGH_VALUE_TRANSACTION
PRICE_VARIANCE_TRIGGER_PCT = 1.5               # variance above this => PRICE_MISMATCH candidate
UNUSUAL_VARIANCE_PCT = 30.0                    # variance above this => UNUSUAL_VARIANCE (overrides price mismatch)
TAX_VARIANCE_TOLERANCE_PCT = 5.0               # tax variance above this (relative) => TAX_MISMATCH

RISK_HIGH_VARIANCE_PCT = 30.0                  # variance above this contributes to HIGH risk
RISK_MEDIUM_VARIANCE_LOW_PCT = 5.0             # variance between LOW and HIGH bound => MEDIUM risk
RISK_MEDIUM_VARIANCE_HIGH_PCT = 30.0

# Auto-resolution confidence threshold per risk level.
# NOTE: HIGH risk is deliberately excluded from ever auto-resolving --
# see decision_service.py / README "Design Tradeoff" section.
CONFIDENCE_THRESHOLDS = {
    RISK_LOW: 90.0,
    RISK_MEDIUM: 95.0,
    RISK_HIGH: 98.0,   # kept for display/reference; HIGH never auto-resolves regardless
}

ESCALATION_CONFIDENCE_FLOOR = 65.0  # below this, the case is too uncertain even for a routine human review queue
