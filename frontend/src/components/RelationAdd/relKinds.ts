export type RelKind =
  | "subset"
  | "instance"
  | "union"
  | "intersection"
  | "difference"
  | "product"
  | "decl"
  | "pair";

export const REL_KIND_LABELS: Record<RelKind, string> = {
  subset: "⊆ sous-ensemble",
  instance: "∈ instance",
  union: "∪ union",
  intersection: "∩ intersection",
  difference: "∖ différence",
  product: "× produit",
  decl: "R ⊆ A × B",
  pair: "(a,b) ∈ R",
};

export const SET_OPS = new Set<RelKind>([
  "union",
  "intersection",
  "difference",
  "product",
]);
