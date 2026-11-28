import { DEFAULT_USER_ID } from "../lib/identity";
export type RelationCandidate = {
  id: string;
  kind: "subset" | "instance" | "pair";
  gauche: string;
  rel: string;
  droite: string;
  statut: "pending" | "accepted" | "rejected";
  fact_id: string | null;
  source: string;
  support?: number;
  auto_accepted?: boolean;
  created_at?: string;
  decided_at?: string | null;
};

export type CandidatesPage = {
  ok: boolean;
  data?: RelationCandidate[];
  total?: number;
  limit?: number;
  offset?: number;
  error?: string;
};

export const CANDIDATES_PAGE_SIZE = 50;

export async function listCandidates(
  userId = DEFAULT_USER_ID,
  statut: RelationCandidate["statut"] = "pending",
  opts: { limit?: number; offset?: number } = {},
): Promise<CandidatesPage> {
  const limit = opts.limit ?? CANDIDATES_PAGE_SIZE;
  const offset = opts.offset ?? 0;
  const q =
    `user_id=${encodeURIComponent(userId)}` +
    `&statut=${statut}` +
    `&limit=${limit}` +
    `&offset=${offset}`;
  const res = await fetch(`/memory/candidates?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function decideCandidate(
  id: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
) {
  const action = accept ? "accept" : "reject";
  const res = await fetch(
    `/memory/candidates/${encodeURIComponent(id)}/${action}?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
