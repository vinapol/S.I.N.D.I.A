import { SET_OPS, type RelKind } from "./relKinds";

export function placeholders(kind: RelKind): [string, string, string] {
  if (kind === "subset") return ["enfant", "parent", ""];
  if (kind === "instance") return ["élément", "ensemble", ""];
  if (SET_OPS.has(kind)) return ["résultat", "A", "B"];
  if (kind === "decl") return ["R", "A", "B"];
  return ["R", "a", "b"];
}
