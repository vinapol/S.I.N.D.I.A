import { DEFAULT_USER_ID } from "../lib/identity";
export type CodeChatTurn = {
  id: string;
  role: string;
  content: string;
  path?: string | null;
  created_at?: string;
};

export async function sendCodeChat(body: {
  userId?: string;
  sessionId: string;
  message: string;
  path?: string | null;
  fileContent?: string | null;
  selection?: string | null;
}): Promise<{
  ok: boolean;
  reply?: string;
  error?: string;
  mode?: string;
  model?: string;
  reloaded?: number;
  has_summary?: boolean;
  written?: Array<{ path: string; abs?: string; ok?: boolean; error?: string }>;
}> {
  const res = await fetch("/code/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: body.userId || DEFAULT_USER_ID,
      session_id: body.sessionId,
      message: body.message,
      path: body.path || null,
      file_content: body.fileContent || null,
      selection: body.selection || null,
    }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function loadCodeChatHistory(
  sessionId: string,
  userId = DEFAULT_USER_ID,
  limit = 200,
): Promise<{ ok: boolean; data?: CodeChatTurn[]; error?: string }> {
  const q = new URLSearchParams({
    user_id: userId,
    session_id: sessionId,
    limit: String(limit),
  });
  const res = await fetch(`/code/chat/history?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
