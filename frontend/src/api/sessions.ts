export type SessionSummary = {
  id: string;
  title: string;
  preview?: string;
  turn_count?: number;
  updated_at?: string;
  created_at?: string;
};

export type SessionDetail = SessionSummary & {
  turns: Array<{ role: string; content: string; intent?: string }>;
};

type OkList = { ok: boolean; data?: SessionSummary[]; error?: string };
type OkOne = { ok: boolean; data?: SessionDetail; error?: string };

export async function listSessions(userId = "moise"): Promise<OkList> {
  const res = await fetch(`/sessions?user_id=${encodeURIComponent(userId)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function getSession(sessionId: string): Promise<OkOne> {
  const res = await fetch(`/sessions/${encodeURIComponent(sessionId)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function createSession(userId = "moise", title?: string): Promise<OkOne> {
  const res = await fetch("/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, title }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function deleteSession(sessionId: string) {
  const res = await fetch(`/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{ ok: boolean; id?: string; error?: string }>;
}
