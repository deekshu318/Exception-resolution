import { useEffect, useState, useCallback } from "react";
import { api } from "./api";
import Dashboard from "./components/Dashboard";
import ExceptionQueue from "./components/ExceptionQueue";
import ExceptionDetail from "./components/ExceptionDetail";
import ChatPanel from "./components/ChatPanel";

export default function App() {
  const [summary, setSummary] = useState({});
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [filter, setFilter] = useState("ALL");
  const [selectedId, setSelectedId] = useState(null);
  const [chatOpen, setChatOpen] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = filter === "ALL" ? {} : { status: filter };
      const [s, list] = await Promise.all([api.getSummary(), api.listExceptions(params)]);
      setSummary(s);
      setItems(list);
    } catch (e) {
      setError(
        `Could not reach the backend at the configured API URL. Make sure the FastAPI server is running (uvicorn main:app --reload) and reachable. Details: ${e.message}`
      );
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return (
    <div className="app-shell">
      <div className="topbar">
        <div className="topbar-brand">
          <div className="brand-mark">AI</div>
          <div className="brand-text">
            <h1>Exception Resolution Command Center</h1>
            <p>Risk-aware human-in-the-loop workbench</p>
          </div>
        </div>
        <div className="topbar-status">
          <span className="live-dot" />
          LIVE · SQLite · Deterministic decision engine
        </div>
      </div>

      <div className="main-content">
        {error ? (
          <div className="error-banner">{error}</div>
        ) : (
          <>
            <Dashboard summary={summary} />
            <ExceptionQueue
              items={items}
              loading={loading}
              activeFilter={filter}
              onFilterChange={setFilter}
              onSelect={setSelectedId}
            />
          </>
        )}
      </div>

      {selectedId && (
        <ExceptionDetail
          transactionId={selectedId}
          onClose={() => setSelectedId(null)}
          onUpdated={refresh}
        />
      )}

      <ChatPanel open={chatOpen} onToggle={() => setChatOpen((o) => !o)} />
    </div>
  );
}
