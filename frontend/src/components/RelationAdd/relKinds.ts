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

// Miroir de norm_symbol (backend) pour comparer des noms de relations :
// sans accents, minuscules, pluriel naïf (situe_dans → situe_dan…).
export function normSymbolFr(s: string): string {
  const t = s
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .trim()
    .toLowerCase();
  if (t.length > 4 && t.endsWith("eaux")) return t.slice(0, -1);
  if (t.length > 4 && t.endsWith("aux")) return t.slice(0, -3) + "al";
  if (
    t.length > 3 &&
    t.endsWith("s") &&
    !t.endsWith("us") &&
    !t.endsWith("is") &&
    !t.endsWith("ss") &&
    !t.endsWith("ois")
  )
    return t.slice(0, -1);
  return t;
}
