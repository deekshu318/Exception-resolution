import { useState, useRef, useEffect } from "react";
import { api } from "../api";

const SUGGESTIONS = [
  "Why was TXN-1042 flagged?",
  "What resolution do you recommend for TXN-1044?",
  "Show high-risk exceptions",
  "Show unresolved exceptions above $1000",
];

export default function ChatPanel({ open, onToggle }) {
  const [messages, setMessages] = useState([
    { role: "assistant", text: "Ask me about any flagged transaction, e.g. \"Why was TXN-1042 flagged?\" or \"Show high-risk exceptions\"." },
  ]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, open]);

  async function send(question) {
    const q = (question ?? input).trim();
    if (!q || sending) return;
    setMessages((m) => [...m, { role: "user", text: q }]);
    setInput("");
    setSending(true);
    try {
      const res = await api.chat(q);
      setMessages((m) => [...m, { role: "assistant", text: res.text }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "assistant", text: `Something went wrong: ${e.message}` }]);
    } finally {
      setSending(false);
    }
  }

  if (!open) {
    return (
      <button className="chat-toggle" onClick={onToggle}>
        💬 Ask the workbench
      </button>
    );
  }

  return (
    <div className="chat-panel">
      <div className="chat-header">
        <span>Exception Assistant</span>
        <button className="drawer-close" onClick={onToggle}>✕</button>
      </div>
      <div className="chat-messages">
        {messages.map((m, i) => (
          <div key={i} className={`chat-msg ${m.role}`}>{m.text}</div>
        ))}
        {sending && <div className="chat-msg assistant">Thinking…</div>}
        <div ref={bottomRef} />
      </div>
      <div className="chat-suggestions">
        {SUGGESTIONS.map((s) => (
          <button key={s} className="filter-chip" onClick={() => send(s)}>{s}</button>
        ))}
      </div>
      <div className="chat-input-row">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder="Ask a question…"
        />
        <button className="btn" onClick={() => send()} disabled={sending}>Send</button>
      </div>
    </div>
  );
}
