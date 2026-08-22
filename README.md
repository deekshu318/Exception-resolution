# AI Exception Resolution Command Center

**Supervity FDE Technical Assessment — Problem 9: Real-Time Exception Resolution Workbench**

An AI-powered, human-in-the-loop operations workbench that detects, prioritizes, explains,
recommends, and resolves business-transaction exceptions — while keeping a deterministic
policy engine (not the LLM) in control of every auto-resolution decision.

---

## 1. Project Overview

Finance/ops teams process a stream of vendor transactions. Some don't match what was expected
(price, quantity, tax, duplicates, unusually large amounts). This app:

1. **Detects** exceptions in a synthetic transaction dataset using deterministic rules.
2. **Scores** each one with a risk level and a confidence score.
3. **Decides**, via a transparent policy, whether the exception can be **auto-resolved** or needs
   **human review** (or is too ambiguous and gets **escalated**).
4. Gives a reviewer an **AI explanation** and an **AI recommendation** for every case, grounded only
   in the transaction's own data.
5. Lets a human **approve / reject / override**, and records every step to an **audit trail**.

## 2. Problem Statement

Build a lightweight web app: a dashboard + exception queue over mock transaction data, with a
chatbot that can explain flagged items and suggest resolutions, automatic resolution above a
confidence threshold, and manual review for everything else.

## 3. Solution

A FastAPI + SQLite backend runs a fully deterministic detection → risk → confidence → decision
pipeline over a seeded synthetic dataset, exposing a small REST API. A React (Vite) frontend
renders the dashboard, exception queue, a per-transaction detail drawer (AI explanation /
recommendation / actions / audit trail), and a lightweight chat assistant.

## 4. Architecture

```
React (Vite)  ──HTTP/JSON──▶  FastAPI  ──▶  Services  ──▶  SQLite
                                  │
                                  ▼
                             AI Service ──▶  LLM API (optional)
                                  │
                                  ▼
                     Deterministic fallback templates
```

Key separation of concerns:

- **Deterministic backend** (`services/decision_service.py`): exception detection, variance,
  risk classification, confidence scoring, auto-resolve vs. human-review decision. No LLM call
  happens anywhere in this file.
- **AI layer** (`services/ai_service.py`, `services/chat_service.py`): explains, summarizes, and
  recommends — grounded strictly in the transaction's own fields — but never decides the outcome.
- The React app never talks to the LLM provider directly (no API key in the browser); every AI
  call is proxied through FastAPI.

## 5. Tech Stack

| Layer      | Choice                | Why |
|------------|-----------------------|-----|
| Frontend   | React + Vite          | Fast dev loop, no build config needed, easy to demo |
| Backend    | Python + FastAPI       | Async, typed, auto-generates OpenAPI docs at `/docs`, quick to build |
| Database   | SQLite                | Zero setup, file-based, persists between restarts, plenty for ~70 synthetic rows |
| AI         | Google Gemini API (optional) | Official `google-genai` SDK, provider-agnostic wrapper, graceful fallback if unavailable |

## 6. Data Description

Synthetic, seeded, deterministic (fixed random seed) — regenerated identically every time the
database is reset. ~70 transactions total.

**Source fields** (represent what would actually be known about a transaction):
`transaction_id, vendor, transaction_date, category, expected_amount, actual_amount,
expected_quantity, actual_quantity, expected_tax, actual_tax`

**Derived fields** (computed by the backend, never hand-authored or LLM-generated):
`exception_type, risk_level, confidence, variance_pct, status, resolution`

### Exception types
`PRICE_MISMATCH`, `QUANTITY_MISMATCH`, `TAX_MISMATCH`, `DUPLICATE_TRANSACTION`,
`HIGH_VALUE_TRANSACTION`, `UNUSUAL_VARIANCE`, `NONE`

### Dataset generation

`backend/data_generator.py` produces:
- **5 controlled demo cases** (`TXN-1041`–`TXN-1045`), one for each core scenario (normal / human
  review / auto-resolve / high-risk-despite-high-confidence / escalated-ambiguous), so the demo is
  reliable every time.
- **~65 randomly generated transactions** (seeded RNG) across normal transactions and every
  exception type, including duplicate pairs, to make the queue look like a realistic workload.

## 7. Risk & Confidence Logic

### Risk (deterministic)
- **HIGH** — amount > $10,000, OR duplicate, OR variance > 30%
- **MEDIUM** — variance 5–30%, OR quantity/tax mismatch
- **LOW** — everything else with an exception

### Confidence (deterministic formula, 50–99 range)
```
base = 90
+ 6   if exception type is a "clean" signal (price / qty / tax / high-value)
- 12  if exception type is inherently ambiguous (duplicate / unusual variance)
- 8   if risk is HIGH, -3 if MEDIUM, +0 if LOW
+ 8   if variance < 1%     (near-exact match)
+ 4   if variance < 5%
- 6   if variance > 25%    (large, harder-to-explain gap)
```

### Decision engine
```
IF no exception                         -> not in queue
IF confidence < 65%                     -> ESCALATED (too uncertain for routine review)
IF risk == HIGH                         -> HUMAN_REVIEW, always — regardless of confidence
IF confidence >= threshold[risk]        -> AUTO_RESOLVED
ELSE                                    -> HUMAN_REVIEW

thresholds = { LOW: 90%, MEDIUM: 95%, HIGH: 98% (reference only, HIGH never auto-resolves) }
```

**This is the core design idea:** high confidence alone is not sufficient to auto-resolve a
high-risk/high-value transaction. Risk and confidence are evaluated together, not confidence alone.

## 8. Features

- Live dashboard: total exceptions, pending review, auto-resolved, human-resolved, high-risk counts
- Filterable exception queue (all / human review / auto-resolved / escalated / resolved)
- Exception detail view: full transaction fields, exception analysis, risk & confidence, decision
- AI explanation ("why was this flagged?") and AI recommendation, grounded in transaction data
- Approve / Reject / Override actions, each finalized exactly once
- Full audit trail per transaction, including AI-fallback disclosure
- Chat assistant with structured query handling: ask about a specific `TXN-####`, or filter by
  risk / status / amount
- Graceful degradation: if the LLM key is missing or the call fails, deterministic fallback
  explanations/recommendations are used automatically and labeled as such — the rest of the app
  (dashboard, resolution, audit trail) keeps working either way

## 9. API Endpoints

```
GET    /health
GET    /dashboard/summary
GET    /exceptions?status=&risk=&min_amount=
GET    /exceptions/{id}
POST   /exceptions/{id}/explain
POST   /exceptions/{id}/recommend
POST   /exceptions/{id}/resolve   { note? }
POST   /exceptions/{id}/reject    { note? }
POST   /exceptions/{id}/override  { note? }
GET    /audit/{id}
POST   /chat                      { question }
POST   /admin/reset               (wipes and re-seeds the demo dataset)
```

Interactive API docs are auto-served at `http://localhost:8000/docs`.

## 10. Setup Instructions

### Requirements
- Python 3.10+
- Node.js 18+

### Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add your GEMINI_API_KEY to enable live AI responses
uvicorn main:app --reload --port 8000
```

The database is created and seeded automatically on first startup (`backend/workbench.db`).
To wipe and re-seed at any time: `curl -X POST http://localhost:8000/admin/reset`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open the URL Vite prints (default `http://localhost:5173`). By default the frontend talks to the
backend at `http://localhost:8000` — override with a `VITE_API_BASE` env var if needed.

## 11. Environment Variables

`backend/.env` (see `.env.example`):

```
GEMINI_API_KEY=       # optional. If empty, AI features use deterministic fallback templates.
GEMINI_MODEL=gemini-3.6-flash
```

## 12. Demo Workflow

1. Open the dashboard — see exception counts.
2. Open **TXN-1042** (medium risk, price mismatch) — see the real transaction data, ask "why was
   this flagged", get a grounded explanation, ask for a recommendation, note confidence (93%) is
   below the 95% threshold for MEDIUM risk, so it's in **Human Review**. Approve it.
3. Open **TXN-1043** (low risk, tiny price variance) — already **Auto-Resolved** because
   confidence clears the LOW-risk threshold.
4. Open **TXN-1044** ($15,000, high value) — confidence is high (96%), but because risk is
   **HIGH**, the policy still routes it to **Human Review** — this is the key design point.
5. Open **TXN-1045** (70% variance, ambiguous) — confidence is too low even for a routine
   review queue, so it's **Escalated**.
6. Show the audit trail on any of the above.
7. Try the chat assistant: "Show high-risk exceptions", "Show unresolved exceptions above $1000".

## 13. Assumptions

1. All transaction data is synthetic; no real financial or customer data is used.
2. This is a prototype, not a production financial system.
3. Exception detection uses deterministic business rules, not a trained model.
4. Confidence is calculated with a deterministic formula, not an ML model, for this prototype.
5. The LLM explains and recommends; it never authorizes a financial action.
6. HIGH-risk exceptions always require human review, regardless of confidence.
7. SQLite is sufficient for this assessment's scale and does not need to support concurrent writers.
8. Authentication and multi-user access are out of scope for this MVP.
9. "Duplicate" transactions are simulated as same vendor + date + amount pairs in the synthetic set.

## 14. Design Tradeoff (the main one)

**Deterministic decision engine vs. LLM-controlled decisions.** Business decision-making
(auto-resolve vs. human review) was deliberately kept out of the LLM's hands. The deterministic
engine — plain Python, testable, reproducible — decides whether an exception is safe to
auto-resolve. The LLM's job is limited to explaining and recommending. This means:

- An unpredictable or hallucinated model response can never directly trigger a financial action.
- Every decision is reproducible and auditable without needing to replay a model call.
- If the LLM API is down, misconfigured, or rate-limited, the whole workflow (detection, risk,
  confidence, auto-resolution, human review, audit trail) keeps working — only the free-text
  explanation/recommendation degrades to a clear, still-accurate template.

## 15. Limitations

- Risk and confidence use simple, transparent rules — not a trained ML/fraud model.
- Chat handles specific supported question shapes rather than unrestricted natural-language-to-SQL.
- No authentication/authorization — single implicit reviewer.
- No RAG/vector search — the AI only reasons over the specific transaction(s) passed to it, which
  is sufficient because there's no external document corpus to retrieve from.
- Not a multi-agent system — one AI service with two grounded tasks (explain, recommend) plus a
  small structured chat router, per the assessment's own scope guidance.

## 16. Future Improvements

Authentication & role-based access · PostgreSQL for multi-user concurrency · real ERP/SAP
ingestion · event-driven transaction streaming · a trained anomaly-detection risk model ·
human-feedback learning loop for the confidence formula · richer analytics/SLA dashboards ·
notifications · production observability (structured logging, tracing, alerting).

## 17. What This Is Not

Not a production financial system, not a fraud-detection model, not a real accounting platform,
not an autonomous financial agent, and not a real SAP/ERP integration. It is a synthetic-data AI
exception-resolution prototype built to demonstrate a risk-aware, human-in-the-loop workflow.
