export type RelationCandidate = {
  id: string;
  kind: "subset" | "instance" | "pair";
  gauche: string;
  rel: string;
  droite: string;
  statut: "pending" | "accepted" | "rejected";
  fact_id: string | null;
  source: string;
  created_at?: string;
  decided_at?: string | null;
};

export async function listCandidates(
  userId = "moise",
  statut: RelationCandidate["statut"] = "pending",
) {
  const q = `user_id=${encodeURIComponent(userId)}&statut=${statut}`;
  const res = await fetch(`/memory/candidates?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{
    ok: boolean;
    data?: RelationCandidate[];
    error?: string;
  }>;
}

export async function decideCandidate(
  id: string,
  accept: boolean,
  userId = "moise",
) {
  const action = accept ? "accept" : "reject";
  const res = await fetch(
    `/memory/candidates/${encodeURIComponent(id)}/${action}?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
