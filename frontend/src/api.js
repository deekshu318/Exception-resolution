const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  getSummary: () => request("/dashboard/summary"),
  listExceptions: (params = {}) => {
    const q = new URLSearchParams(params).toString();
    return request(`/exceptions${q ? `?${q}` : ""}`);
  },
  getExceptionDetail: (id) => request(`/exceptions/${id}`),
  explain: (id) => request(`/exceptions/${id}/explain`, { method: "POST" }),
  recommend: (id) => request(`/exceptions/${id}/recommend`, { method: "POST" }),
  resolve: (id, note) => request(`/exceptions/${id}/resolve`, { method: "POST", body: JSON.stringify({ note }) }),
  reject: (id, note) => request(`/exceptions/${id}/reject`, { method: "POST", body: JSON.stringify({ note }) }),
  override: (id, note) => request(`/exceptions/${id}/override`, { method: "POST", body: JSON.stringify({ note }) }),
  getAudit: (id) => request(`/audit/${id}`),
  chat: (question) => request("/chat", { method: "POST", body: JSON.stringify({ question }) }),
};
