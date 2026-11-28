import { deleteUrl, postJson } from "./http";
import { DEFAULT_USER_ID } from "../lib/identity";

export async function createSetOp(
  result: string, op: string, left: string, right: string, userId = DEFAULT_USER_ID,
) {
  return postJson("/memory/relations/set_op", {
    user_id: userId, result, op, left, right,
  });
}

export async function deleteSetOp(result: string, userId = DEFAULT_USER_ID) {
  const q = new URLSearchParams({ user_id: userId, result });
  return deleteUrl(`/memory/relations/set_op?${q}`);
}

export async function createDecl(
  name: string, domain: string, codomain: string, userId = DEFAULT_USER_ID,
) {
  return postJson("/memory/relations/decl", {
    user_id: userId, name, domain, codomain,
  });
}

export async function deleteDecl(name: string, userId = DEFAULT_USER_ID) {
  const q = new URLSearchParams({ user_id: userId, name });
  return deleteUrl(`/memory/relations/decl?${q}`);
}

export async function createPair(
  relName: string, leftEl: string, rightEl: string, userId = DEFAULT_USER_ID,
) {
  return postJson("/memory/relations/pair", {
    user_id: userId, rel_name: relName, left_el: leftEl, right_el: rightEl,
  });
}

export async function deletePair(
  relName: string, leftEl: string, rightEl: string, userId = DEFAULT_USER_ID,
) {
  const q = new URLSearchParams({
    user_id: userId, rel_name: relName, left_el: leftEl, right_el: rightEl,
  });
  return deleteUrl(`/memory/relations/pair?${q}`);
}

// Renomme un symbole partout dans le graphe de relations (correction de
// faute d'orthographe, onglet « Éléments » de la view Relations).
export async function renameSymbol(
  ancien: string, nouveau: string, userId = DEFAULT_USER_ID,
) {
  const res = await fetch("/memory/relations/symbol", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, ancien, nouveau }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "renommage refusé");
  return data;
}
