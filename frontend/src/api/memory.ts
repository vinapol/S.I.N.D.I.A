export type {
  DeclRel,
  Fact,
  InstanceRel,
  PairRel,
  SetOpRel,
  SubsetRel,
} from "./memoryTypes";

export async function listFacts(userId = "moise") {
  const res = await fetch(`/memory/facts?user_id=${encodeURIComponent(userId)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{
    ok: boolean;
    data?: import("./memoryTypes").Fact[];
    error?: string;
  }>;
}

export async function createFact(content: string, tags: string[] = [], userId = "moise") {
  const res = await fetch("/memory/facts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, content, tags }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function updateFact(
  id: string, content: string, tags?: string[], userId = "moise",
) {
  const res = await fetch(`/memory/facts/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, content, tags }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function deleteFact(id: string, userId = "moise") {
  const q = `user_id=${encodeURIComponent(userId)}`;
  const res = await fetch(`/memory/facts/${encodeURIComponent(id)}?${q}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
