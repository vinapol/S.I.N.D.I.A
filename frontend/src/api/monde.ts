import { DEFAULT_USER_ID } from "../lib/identity";

export type MondeAtom = {
  domain: string;
  pred: string;
  args: string[];
  value?: string | null;
  cmp?: string | null;
  high?: string | null;
};

export type MondeProposal = {
  id: string;
  user_id: string;
  statut: string;
  name: string;
  preconditions: MondeAtom[];
  add: MondeAtom[];
  delete: MondeAtom[];
  summary: string;
  created_at: string;
};

export async function listMondeProposals(
  userId = DEFAULT_USER_ID,
): Promise<MondeProposal[]> {
  const res = await fetch(
    `/world/monde/proposals?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  return Array.isArray(body.data) ? body.data : [];
}

export async function decideMondeProposal(
  id: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
): Promise<void> {
  const verb = accept ? "accept" : "reject";
  const res = await fetch(
    `/world/monde/proposals/${encodeURIComponent(id)}/${verb}?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  if (body && body.ok === false) {
    throw new Error(body.error || "décision refusée");
  }
}
