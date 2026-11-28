import type { InstanceRel, SubsetRel } from "./memory";
import type { ComposeRel, DeclRel, PairRel, SetOpRel } from "./memory";

export type RelData = {
  subsets: SubsetRel[];
  instances: InstanceRel[];
  set_ops?: SetOpRel[];
  decls?: DeclRel[];
  pairs?: PairRel[];
  composes?: ComposeRel[];
};

export async function listRelations(userId = "moise") {
  const res = await fetch(
    `/memory/relations?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{ ok: boolean; data?: RelData; error?: string }>;
}

export async function createSubset(child: string, parent: string, userId = "moise") {
  const res = await fetch("/memory/relations/subset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, child, parent }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function deleteSubset(child: string, parent: string, userId = "moise") {
  const q = new URLSearchParams({ user_id: userId, child, parent });
  const res = await fetch(`/memory/relations/subset?${q}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function createInstance(
  element: string,
  setName: string,
  userId = "moise",
  mediaUri?: string | null,
) {
  const res = await fetch("/memory/relations/instance", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: userId,
      element,
      set_name: setName,
      media_uri: mediaUri || undefined,
    }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export * from "./relationsExtra";
