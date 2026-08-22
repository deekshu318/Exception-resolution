export default function Dashboard({ summary }) {
  const cards = [
    { label: "Total Exceptions", value: summary.total_exceptions, cls: "" },
    { label: "Pending Review", value: summary.pending_review, cls: "accent-amber" },
    { label: "Auto-Resolved", value: summary.auto_resolved, cls: "accent-teal" },
    { label: "Human Resolved", value: summary.human_resolved, cls: "" },
    { label: "High Risk", value: summary.high_risk, cls: "accent-red" },
  ];

  return (
    <div className="metric-grid">
      {cards.map((c) => (
        <div key={c.label} className={`metric-card ${c.cls}`}>
          <div className="metric-label">{c.label}</div>
          <div className="metric-value">{c.value ?? "–"}</div>
        </div>
      ))}
    </div>
  );
}
