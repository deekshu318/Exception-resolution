from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional

from database import init_db
from services import exception_service, ai_service, audit_service, chat_service, decision_service
from schemas import ResolveRequest, ChatRequest
from constants import STATUS_RESOLVED, STATUS_REJECTED, STATUS_OVERRIDDEN, STATUS_AUTO_RESOLVED

app = FastAPI(title="AI Exception Resolution Command Center", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # local demo only -- restrict in production
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db(reset=False)
    exception_service.seed_database(reset=False)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/dashboard/summary")
def dashboard_summary():
    return exception_service.get_dashboard_summary()


@app.get("/exceptions")
def get_exceptions(
    status: Optional[str] = Query(None),
    risk: Optional[str] = Query(None),
    min_amount: Optional[float] = Query(None),
):
    return exception_service.list_exceptions(status=status, risk=risk, min_amount=min_amount)


@app.get("/exceptions/{transaction_id}")
def get_exception(transaction_id: str):
    txn = exception_service.get_transaction(transaction_id)
    if not txn:
        raise HTTPException(status_code=404, detail=f"Transaction {transaction_id} not found")
    # Deterministic threshold/reason from the decision engine (never LLM-generated).
    txn.update(decision_service.explain_decision(
        txn["exception_type"], txn["risk_level"], txn["confidence"], txn["status"]
    ))
    return txn


@app.post("/exceptions/{transaction_id}/explain")
def explain(transaction_id: str):
    txn = exception_service.get_transaction(transaction_id)
    if not txn:
        raise HTTPException(status_code=404, detail=f"Transaction {transaction_id} not found")
    result = ai_service.explain_exception(txn)
    audit_service.add_event(transaction_id, "AI explanation generated" + (" (fallback template)" if result["source"] == "fallback" else ""))
    return result


@app.post("/exceptions/{transaction_id}/recommend")
def recommend(transaction_id: str):
    txn = exception_service.get_transaction(transaction_id)
    if not txn:
        raise HTTPException(status_code=404, detail=f"Transaction {transaction_id} not found")
    result = ai_service.recommend_resolution(txn)
    audit_service.add_event(transaction_id, "AI recommendation generated" + (" (fallback template)" if result["source"] == "fallback" else ""))
    return result


def _finalize(transaction_id: str, new_status: str, resolution_label: str, note: Optional[str]):
    txn = exception_service.get_transaction(transaction_id)
    if not txn:
        raise HTTPException(status_code=404, detail=f"Transaction {transaction_id} not found")
    if txn["status"] in (STATUS_RESOLVED, STATUS_REJECTED, STATUS_OVERRIDDEN, STATUS_AUTO_RESOLVED):
        raise HTTPException(status_code=400, detail=f"Transaction {transaction_id} is already finalized ({txn['status']})")

    resolution_text = resolution_label + (f": {note}" if note else "")
    updated_at = exception_service.update_status(transaction_id, new_status, resolution_text)
    audit_service.add_event(transaction_id, f"Reviewer {resolution_label.lower()}" + (f" -- {note}" if note else ""), updated_at)
    return exception_service.get_transaction(transaction_id)


@app.post("/exceptions/{transaction_id}/resolve")
def resolve(transaction_id: str, body: ResolveRequest = ResolveRequest()):
    return _finalize(transaction_id, STATUS_RESOLVED, "Approved", body.note)


@app.post("/exceptions/{transaction_id}/reject")
def reject(transaction_id: str, body: ResolveRequest = ResolveRequest()):
    return _finalize(transaction_id, STATUS_REJECTED, "Rejected", body.note)


@app.post("/exceptions/{transaction_id}/override")
def override(transaction_id: str, body: ResolveRequest = ResolveRequest()):
    return _finalize(transaction_id, STATUS_OVERRIDDEN, "Overridden", body.note)


@app.get("/audit/{transaction_id}")
def audit(transaction_id: str):
    txn = exception_service.get_transaction(transaction_id)
    if not txn:
        raise HTTPException(status_code=404, detail=f"Transaction {transaction_id} not found")
    return audit_service.get_trail(transaction_id)


@app.post("/chat")
def chat(body: ChatRequest):
    if not body.question or not body.question.strip():
        raise HTTPException(status_code=400, detail="question must not be empty")
    return chat_service.handle_question(body.question)


@app.post("/admin/reset")
def admin_reset():
    """Convenience endpoint to wipe and re-seed the demo dataset."""
    exception_service.seed_database(reset=True)
    return {"status": "reset complete"}
