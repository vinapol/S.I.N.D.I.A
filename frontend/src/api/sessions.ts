import { DEFAULT_USER_ID } from "../lib/identity";
export type SessionSummary = {
  id: string;
  title: string;
  preview?: string;
  turn_count?: number;
  updated_at?: string;
  created_at?: string;
  project_id?: string | null;
};

export type SessionDetail = SessionSummary & {
  turns: Array<{ role: string; content: string; intent?: string }>;
};

type OkList = {
  ok: boolean;
  data?: SessionSummary[];
  error?: string;
  scope?: string;
  project_id?: string | null;
};
type OkOne = { ok: boolean; data?: SessionDetail; error?: string };

export async function listSessions(
  userId = DEFAULT_USER_ID,
  opts?: { projectId?: string | null },
): Promise<OkList> {
  const q = new URLSearchParams({ user_id: userId });
  if (opts?.projectId) {
    q.set("scope", "project");
    q.set("project_id", opts.projectId);
  } else {
    q.set("scope", "base");
  }
  const res = await fetch(`/sessions?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function getSession(sessionId: string): Promise<OkOne> {
  const res = await fetch(`/sessions/${encodeURIComponent(sessionId)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function createSession(
  userId = DEFAULT_USER_ID,
  title?: string,
  projectId?: string | null,
): Promise<OkOne> {
  const res = await fetch("/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: userId,
      title,
      project_id: projectId || null,
    }),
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

export async function patchSession(
  sessionId: string,
  body: {
    title?: string;
    project_id?: string | null;
    clear_project?: boolean;
  },
): Promise<OkOne> {
  const res = await fetch(`/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
