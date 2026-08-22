const FILTERS = [
  { key: "ALL", label: "All" },
  { key: "HUMAN_REVIEW", label: "Human Review" },
  { key: "AUTO_RESOLVED", label: "Auto-Resolved" },
  { key: "ESCALATED", label: "Escalated" },
  { key: "RESOLVED", label: "Resolved" },
];

function confidenceColor(conf) {
  if (conf == null) return "var(--text-faint)";
  if (conf >= 90) return "var(--accent-teal)";
  if (conf >= 70) return "var(--accent-amber)";
  return "var(--accent-red)";
}

export default function ExceptionQueue({ items, loading, activeFilter, onFilterChange, onSelect }) {
  return (
    <div className="panel">
      <div className="panel-header">
        <h2>Exception Queue</h2>
        <div className="filter-row">
          {FILTERS.map((f) => (
            <button
              key={f.key}
              className={`filter-chip ${activeFilter === f.key ? "active" : ""}`}
              onClick={() => onFilterChange(f.key)}
            >
              {f.label}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <div className="loading-state">Loading exception queue…</div>
      ) : items.length === 0 ? (
        <div className="empty-state">No exceptions match this filter.</div>
      ) : (
        <table className="queue-table">
          <thead>
            <tr>
              <th>Transaction</th>
              <th>Vendor</th>
              <th>Exception Type</th>
              <th>Amount</th>
              <th>Risk</th>
              <th>Confidence</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {items.map((t) => (
              <tr key={t.transaction_id} onClick={() => onSelect(t.transaction_id)}>
                <td className="txn-id">{t.transaction_id}</td>
                <td>{t.vendor}</td>
                <td>{t.exception_type.replace(/_/g, " ")}</td>
                <td className="amount">${t.actual_amount.toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                <td>
                  <span className={`badge risk-${t.risk_level}`}>{t.risk_level}</span>
                </td>
                <td>
                  <div className="confidence-cell">
                    <div className="confidence-track">
                      <div
                        className="confidence-fill"
                        style={{ width: `${t.confidence ?? 0}%`, background: confidenceColor(t.confidence) }}
                      />
                    </div>
                    <span className="confidence-num">{t.confidence != null ? `${t.confidence}%` : "–"}</span>
                  </div>
                </td>
                <td>
                  <span className={`badge status-${t.status}`}>{t.status.replace(/_/g, " ")}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
