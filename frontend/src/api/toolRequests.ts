import { DEFAULT_USER_ID } from "../lib/identity";
export type ToolRequest = {
  id: string;
  name_slug: string;
  intent: string;
  why?: string;
  priority?: number;
  source?: string;
  statut: string;
  md_path?: string | null;
  created_at?: string;
  args_schema?: Record<string, unknown>;
};

export async function listToolRequests(
  userId = DEFAULT_USER_ID,
  statut = "pending",
): Promise<{ ok: boolean; data?: ToolRequest[]; count?: number; error?: string }> {
  const res = await fetch(
    `/assist/tools/requests?user_id=${encodeURIComponent(userId)}&statut=${encodeURIComponent(statut)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function decideToolRequest(
  id: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; statut?: string; error?: string }> {
  const res = await fetch(
    `/assist/tools/requests/${encodeURIComponent(id)}/decide`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, accept }),
    },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fetchToolRequestSpec(
  id: string,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; markdown?: string; md_path?: string; error?: string }> {
  const res = await fetch(
    `/assist/tools/requests/${encodeURIComponent(id)}/spec?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
