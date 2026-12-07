import { DEFAULT_USER_ID } from "../lib/identity";

export type IdeApprovalBadge = {
  path: string;
  reason: string;
};

export type IdeApproval = {
  id: string;
  user_id: string;
  op: string;
  slug: string;
  args: Record<string, unknown>;
  args_hash: string;
  statut: string;
  summary: string;
  badges: IdeApprovalBadge[];
  result?: Record<string, unknown> | null;
  created_at: string;
  expires_at: string;
  decided_at?: string | null;
};

export async function listIdeApprovals(
  userId = DEFAULT_USER_ID,
): Promise<IdeApproval[]> {
  const res = await fetch(
    `/ide/approvals?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  return Array.isArray(body.data) ? body.data : [];
}

export async function decideIdeApproval(
  id: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
): Promise<{ result?: Record<string, unknown>; approval?: IdeApproval }> {
  const verb = accept ? "accept" : "reject";
  const res = await fetch(
    `/ide/approvals/${encodeURIComponent(id)}/${verb}?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  if (body && body.ok === false) {
    throw new Error(body.error || "décision refusée");
  }
  return body;
}
