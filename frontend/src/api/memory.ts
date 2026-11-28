import { DEFAULT_USER_ID } from "../lib/identity";
export type {
  ComposeRel,
  DeclRel,
  Fact,
  InstanceRel,
  PairRel,
  SetOpRel,
  SubsetRel,
} from "./memoryTypes";

export type FactsFilter = {
  /** true → ne montrer que les faits en conflit ; false/undefined → tous. */
  conflit?: boolean;
  /** true → inclure les faits rétractés / expirés (historique). */
  include_expired?: boolean;
  /** user|mail|code|machine|web|doc|causal|all — défaut côté UI : all. */
  provenance?: string;
  /** Recherche libre dans content / source / tags. */
  q?: string;
  /** recent | confidence */
  sort?: "recent" | "confidence";
};

export async function listFacts(userId = DEFAULT_USER_ID, filter: FactsFilter = {}) {
  const q = new URLSearchParams({ user_id: userId });
  if (filter.conflit !== undefined) q.set("conflit", String(filter.conflit));
  if (filter.include_expired) q.set("include_expired", "1");
  if (filter.provenance) q.set("provenance", filter.provenance);
  if (filter.q?.trim()) q.set("q", filter.q.trim());
  if (filter.sort) q.set("sort", filter.sort);
  const res = await fetch(`/memory/facts?${q.toString()}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{
    ok: boolean;
    data?: import("./memoryTypes").Fact[];
    count?: number;
    error?: string;
  }>;
}

export async function createFact(content: string, tags: string[] = [], userId = DEFAULT_USER_ID) {
  const res = await fetch("/memory/facts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, content, tags }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function updateFact(
  id: string, content: string, tags?: string[], userId = DEFAULT_USER_ID,
) {
  const res = await fetch(`/memory/facts/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, content, tags }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function deleteFact(id: string, userId = DEFAULT_USER_ID) {
  const q = `user_id=${encodeURIComponent(userId)}`;
  const res = await fetch(`/memory/facts/${encodeURIComponent(id)}?${q}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function resolveFact(id: string, userId = DEFAULT_USER_ID) {
  const res = await fetch("/memory/facts/resolve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, fact_id: id }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
