import type { InstanceRel, SubsetRel } from "./memory";
import type { ComposeRel, DeclRel, PairRel, SetOpRel } from "./memory";
import { DEFAULT_USER_ID } from "../lib/identity";

export type RelData = {
  subsets: SubsetRel[];
  instances: InstanceRel[];
  set_ops?: SetOpRel[];
  decls?: DeclRel[];
  pairs?: PairRel[];
  composes?: ComposeRel[];
};

export async function listRelations(userId = DEFAULT_USER_ID) {
  const res = await fetch(
    `/memory/relations?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{ ok: boolean; data?: RelData; error?: string }>;
}

export async function createSubset(child: string, parent: string, userId = DEFAULT_USER_ID) {
  const res = await fetch("/memory/relations/subset", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, child, parent }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function deleteSubset(child: string, parent: string, userId = DEFAULT_USER_ID) {
  const q = new URLSearchParams({ user_id: userId, child, parent });
  const res = await fetch(`/memory/relations/subset?${q}`, { method: "DELETE" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function createInstance(
  element: string,
  setName: string,
  userId = DEFAULT_USER_ID,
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
