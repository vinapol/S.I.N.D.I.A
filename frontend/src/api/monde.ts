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
  execution?: {
    real?: boolean;
    model_only?: boolean;
    steps?: string[];
    reversible?: boolean;
  };
  outcome?: {
    status?: string;
    real?: boolean;
    notes?: string[];
    event_id?: string;
    sources?: Array<{ url?: string; domain?: string; title?: string }>;
    checks?: Array<{
      slot: string;
      expected?: string | null;
      observed?: string | null;
      cmp?: string;
      ok?: boolean;
    }>;
  } | null;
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
): Promise<{ outcome?: MondeProposal["outcome"] }> {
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
  return body;
}
