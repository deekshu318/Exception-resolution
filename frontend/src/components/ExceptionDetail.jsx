import { useEffect, useState } from "react";
import { api } from "../api";

const FINAL_STATUSES = ["RESOLVED", "REJECTED", "OVERRIDDEN", "AUTO_RESOLVED"];

function fmtMoney(n) {
  return `$${Number(n).toLocaleString(undefined, { minimumFractionDigits: 2 })}`;
}

export default function ExceptionDetail({ transactionId, onClose, onUpdated }) {
  const [txn, setTxn] = useState(null);
  const [audit, setAudit] = useState([]);
  const [explanation, setExplanation] = useState(null);
  const [recommendation, setRecommendation] = useState(null);
  const [loadingAi, setLoadingAi] = useState({ explain: false, recommend: false });
  const [actionLoading, setActionLoading] = useState(false);
  const [error, setError] = useState(null);

  async function loadAll() {
    setError(null);
    try {
      const [t, a] = await Promise.all([api.getExceptionDetail(transactionId), api.getAudit(transactionId)]);
      setTxn(t);
      setAudit(a);
    } catch (e) {
      setError(e.message);
    }
  }

  useEffect(() => {
    setTxn(null);
    setExplanation(null);
    setRecommendation(null);
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [transactionId]);

  async function handleExplain() {
    setLoadingAi((s) => ({ ...s, explain: true }));
    setError(null);
    try {
      const res = await api.explain(transactionId);
      setExplanation(res);
      loadAll();
    } catch (e) {
      setError(e.message);
    } finally {
      setLoadingAi((s) => ({ ...s, explain: false }));
    }
  }

  async function handleRecommend() {
    setLoadingAi((s) => ({ ...s, recommend: true }));
    setError(null);
    try {
      const res = await api.recommend(transactionId);
      setRecommendation(res);
      loadAll();
    } catch (e) {
      setError(e.message);
    } finally {
      setLoadingAi((s) => ({ ...s, recommend: false }));
    }
  }

  async function handleAction(action) {
    if (FINAL_STATUSES.includes(txn?.status)) {
      return;
    }
    setActionLoading(true);
    setError(null);
    try {
      const fn = { approve: api.resolve, reject: api.reject, override: api.override }[action];
      const updated = await fn(transactionId);
      setTxn(updated);
      await loadAll();
      onUpdated?.();
    } catch (e) {
      setError(e.message);
    } finally {
      setActionLoading(false);
    }
  }

  if (!txn) {
    return (
      <>
        <div className="drawer-backdrop" onClick={onClose} />
        <div className="drawer">
          <div className="drawer-header">
            <div>
              <h2>{transactionId}</h2>
              <p>Loading…</p>
            </div>
            <button className="drawer-close" onClick={onClose}>✕</button>
          </div>
        </div>
      </>
    );
  }

  const isFinal = FINAL_STATUSES.includes(txn.status);
  const priceMismatch = txn.actual_amount !== txn.expected_amount;
  const qtyMismatch = txn.actual_quantity !== txn.expected_quantity;
  const taxMismatch = txn.actual_tax !== txn.expected_tax;

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} />
      <div className="drawer">
        <div className="drawer-header">
          <div>
            <h2>{txn.transaction_id}</h2>
            <p>{txn.vendor} · {txn.transaction_date} · {txn.category}</p>
          </div>
          <button className="drawer-close" onClick={onClose}>✕</button>
        </div>

        <div className="drawer-body">
          {error && <div className="error-banner">{error}</div>}

          <div className="section-title">Transaction Details</div>
          <div className="field-grid">
            <div className="field">
              <div className="field-label">Expected Amount</div>
              <div className="field-value">{fmtMoney(txn.expected_amount)}</div>
            </div>
            <div className="field">
              <div className="field-label">Actual Amount</div>
              <div className={`field-value ${priceMismatch ? "mismatch" : ""}`}>{fmtMoney(txn.actual_amount)}</div>
            </div>
            <div className="field">
              <div className="field-label">Expected Quantity</div>
              <div className="field-value">{txn.expected_quantity}</div>
            </div>
            <div className="field">
              <div className="field-label">Actual Quantity</div>
              <div className={`field-value ${qtyMismatch ? "mismatch" : ""}`}>{txn.actual_quantity}</div>
            </div>
            <div className="field">
              <div className="field-label">Expected Tax</div>
              <div className="field-value">{fmtMoney(txn.expected_tax)}</div>
            </div>
            <div className="field">
              <div className="field-label">Actual Tax</div>
              <div className={`field-value ${taxMismatch ? "mismatch" : ""}`}>{fmtMoney(txn.actual_tax)}</div>
            </div>
          </div>

          <div className="section-title">Exception Analysis</div>
          <div className="field-grid">
            <div className="field">
              <div className="field-label">Exception Type</div>
              <div className="field-value">{txn.exception_type.replace(/_/g, " ")}</div>
            </div>
            <div className="field">
              <div className="field-label">Variance</div>
              <div className="field-value">{txn.variance_pct}%</div>
            </div>
            <div className="field">
              <div className="field-label">Risk</div>
              <div className="field-value">
                <span className={`badge risk-${txn.risk_level}`}>{txn.risk_level}</span>
              </div>
            </div>
            <div className="field">
              <div className="field-label">Confidence</div>
              <div className="field-value">{txn.confidence}%</div>
            </div>
            {txn.required_threshold != null && (
              <div className="field">
                <div className="field-label">Required Threshold</div>
                <div className="field-value">
                  {txn.required_threshold}%
                  <span className={`threshold-chip ${txn.threshold_passed ? "pass" : "fail"}`}>
                    {txn.threshold_passed ? "✓ satisfied" : "✕ not met"}
                  </span>
                </div>
              </div>
            )}
          </div>
          <div className="field" style={{ marginTop: 10 }}>
            <div className="field-label">Decision</div>
            <div className="field-value">
              <span className={`badge status-${txn.status}`}>{txn.status.replace(/_/g, " ")}</span>
              {txn.resolution ? <span style={{ marginLeft: 8, color: "var(--text-secondary)" }}>{txn.resolution}</span> : null}
            </div>
          </div>

          {txn.decision_reason && (
            <>
              <div className="section-title">Decision Logic</div>
              <div className="decision-reason">
                <span className="ai-source">Deterministic business rule — not AI-generated</span>
                {txn.decision_reason}
              </div>
            </>
          )}

          <div className="section-title">AI Explanation</div>
          {explanation && (
            <div className="ai-box">
              <span className="ai-source">{explanation.source === "llm" ? "Generated by LLM" : "Deterministic fallback (no LLM key configured / call failed)"}</span>
              {explanation.text}
            </div>
          )}
          <div className="btn-row">
            <button className="btn" onClick={handleExplain} disabled={loadingAi.explain}>
              {loadingAi.explain ? "Thinking…" : explanation ? "Regenerate Explanation" : "Why was this flagged?"}
            </button>
          </div>

          <div className="section-title">AI Recommendation</div>
          {recommendation && (
            <div className="ai-box">
              <span className="ai-source">{recommendation.source === "llm" ? "Generated by LLM" : "Deterministic fallback (no LLM key configured / call failed)"}</span>
              {recommendation.text}
            </div>
          )}
          <div className="btn-row">
            <button className="btn" onClick={handleRecommend} disabled={loadingAi.recommend}>
              {loadingAi.recommend ? "Thinking…" : "What resolution do you recommend?"}
            </button>
          </div>

          <div className="section-title">Actions</div>
          {isFinal ? (
            <div className="finalized-banner">Finalized as {txn.status.replace(/_/g, " ")} — {txn.resolution}</div>
          ) : (
            <div className="btn-row">
              <button className="btn btn-primary" disabled={actionLoading} onClick={() => handleAction("approve")}>Approve</button>
              <button className="btn btn-danger" disabled={actionLoading} onClick={() => handleAction("reject")}>Reject</button>
              <button className="btn btn-neutral" disabled={actionLoading} onClick={() => handleAction("override")}>Override</button>
            </div>
          )}

          <div className="section-title">Audit Trail</div>
          <div className="audit-log">
            {audit.map((a, i) => (
              <div className="audit-line" key={i}>
                <span className="t">{new Date(a.timestamp).toLocaleString()}</span>
                <span className="e">{a.event}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
