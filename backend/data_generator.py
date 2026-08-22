"""
Generates the synthetic transaction dataset used by the whole application.

Design goals:
  - Deterministic (fixed random seed) so every run / demo looks the same.
  - Contains a handful of hand-picked "controlled demo cases" (TXN-1041..1045)
    that reliably exercise every branch of the decision engine, plus ~65
    additional randomly-generated transactions for a realistic-looking queue.
  - Only SOURCE fields are generated here. Derived fields (exception_type,
    risk_level, confidence, status) are computed later by decision_service,
    never hand-authored -- this keeps the "AI didn't invent the business
    logic" boundary honest.
"""
import random
from datetime import datetime, timedelta

random.seed(42)

VENDORS = [
    "ABC Supplies", "XYZ Corp", "Global Ltd", "Apex Logistics", "Meridian Parts",
    "Northwind Traders", "Summit Materials", "Vertex Components", "Blue Harbor Co",
    "Falcon Freight", "Redwood Industrial", "Pioneer Chemicals", "Sterling Office Supply",
    "Crestview Manufacturing", "Delta Packaging",
]

CATEGORIES = [
    "Raw Materials", "Office Supplies", "Logistics", "IT Equipment",
    "Professional Services", "Maintenance", "Packaging", "Utilities",
]

BASE_DATE = datetime(2026, 6, 1)


def _date_str(offset_days: int) -> str:
    return (BASE_DATE + timedelta(days=offset_days)).strftime("%Y-%m-%d")


def _now_iso(offset_minutes: int = 0) -> str:
    return (datetime(2026, 8, 20, 9, 0, 0) + timedelta(minutes=offset_minutes)).isoformat()


def _mk(txn_id, vendor, day_offset, category, exp_amt, act_amt, exp_qty, act_qty, exp_tax, act_tax, created_offset_min):
    return {
        "transaction_id": txn_id,
        "vendor": vendor,
        "transaction_date": _date_str(day_offset),
        "category": category,
        "expected_amount": round(exp_amt, 2),
        "actual_amount": round(act_amt, 2),
        "expected_quantity": exp_qty,
        "actual_quantity": act_qty,
        "expected_tax": round(exp_tax, 2),
        "actual_tax": round(act_tax, 2),
        "created_at": _now_iso(created_offset_min),
    }


def _controlled_demo_cases():
    """The 5 hand-picked cases described in the project brief."""
    return [
        # DEMO CASE 5 - normal transaction, no exception, never enters the queue
        _mk("TXN-1041", "Apex Logistics", 60, "Logistics",
            1200.00, 1200.00, 10, 10, 96.00, 96.00, 0),

        # DEMO CASE 2 - clear price mismatch, medium risk -> human review
        _mk("TXN-1042", "ABC Supplies", 61, "Raw Materials",
            4500.00, 4850.00, 20, 20, 360.00, 360.00, 5),

        # DEMO CASE 1 - tiny variance, low risk, high confidence -> auto-resolved
        _mk("TXN-1043", "XYZ Corp", 62, "Office Supplies",
            100.00, 102.00, 5, 5, 8.00, 8.16, 10),

        # DEMO CASE 3 - high value, high risk -> ALWAYS human review, even though confidence is high
        _mk("TXN-1044", "Global Ltd", 63, "IT Equipment",
            15000.00, 15000.00, 3, 3, 1200.00, 1200.00, 15),

        # DEMO CASE 4 - large, ambiguous variance -> escalated (too uncertain for routine review)
        _mk("TXN-1045", "Meridian Parts", 64, "Professional Services",
            2000.00, 3400.00, 1, 1, 160.00, 272.00, 20),
    ]


def _random_transactions(count: int, start_index: int):
    txns = []
    for i in range(count):
        idx = start_index + i
        txn_id = f"TXN-{1100 + idx}"
        vendor = random.choice(VENDORS)
        category = random.choice(CATEGORIES)
        day_offset = random.randint(0, 75)
        created_offset = 30 + idx * 7

        exp_amount = round(random.uniform(80, 9000), 2)
        exp_qty = random.randint(1, 50)
        exp_tax = round(exp_amount * 0.08, 2)

        scenario = random.choices(
            ["normal", "price", "qty", "tax", "high_value", "unusual", "duplicate"],
            weights=[38, 18, 10, 8, 10, 8, 8],
            k=1,
        )[0]

        act_amount, act_qty, act_tax = exp_amount, exp_qty, exp_tax

        if scenario == "normal":
            pass
        elif scenario == "price":
            act_amount = round(exp_amount * random.uniform(1.02, 1.15), 2)
        elif scenario == "qty":
            act_qty = exp_qty + random.choice([-3, -2, -1, 1, 2, 3, 4])
            act_qty = max(act_qty, 0)
        elif scenario == "tax":
            act_tax = round(exp_tax * random.uniform(1.08, 1.3), 2)
        elif scenario == "high_value":
            exp_amount = round(random.uniform(10500, 30000), 2)
            act_amount = exp_amount
            exp_tax = round(exp_amount * 0.08, 2)
            act_tax = exp_tax
        elif scenario == "unusual":
            act_amount = round(exp_amount * random.uniform(1.35, 2.2), 2)
        elif scenario == "duplicate":
            act_amount = exp_amount  # duplicate flag handled post-hoc by matching pairs

        txns.append(_mk(txn_id, vendor, day_offset, category,
                         exp_amount, act_amount, exp_qty, act_qty, exp_tax, act_tax,
                         created_offset))

        # For "duplicate" scenario, immediately add a near-identical sibling transaction
        if scenario == "duplicate":
            idx2 = start_index + count + i  # keep IDs unique-ish, resolved by caller renumbering
            dup_id = f"TXN-{1100 + idx}D"
            txns.append(_mk(dup_id, vendor, day_offset, category,
                             exp_amount, act_amount, exp_qty, act_qty, exp_tax, act_tax,
                             created_offset + 1))

    return txns


def generate_dataset(random_count: int = 65):
    dataset = _controlled_demo_cases()
    dataset += _random_transactions(random_count, start_index=len(dataset))
    return dataset
