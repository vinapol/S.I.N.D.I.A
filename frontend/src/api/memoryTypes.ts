export type Fact = {
  id: string;
  content: string;
  tags: string[];
  created_at?: string;
  updated_at?: string;
  conflit?: boolean;
  source?: string;
  provenance?: string;
  confiance?: number;
  valid_from?: string;
  valid_until?: string | null;
};

export type SubsetRel = { child: string; parent: string };
export type InstanceRel = {
  element: string;
  set_name: string;
  /** Force d'appartenance (apprentissage mail / domaines) — défaut 1 */
  poids?: number;
};
export type SetOpRel = {
  result: string;
  op: "union" | "intersection" | "difference" | "product" | string;
  left: string;
  right: string;
};
export type DeclRel = { name: string; domain: string; codomain: string };
export type PairRel = { rel_name: string; left_el: string; right_el: string };
/** A ∪ B ⇒ C avec poids (composition code) */
export type ComposeRel = {
  left_el: string;
  right_el: string;
  result: string;
  poids?: number;
  recipe_id?: string | null;
  source?: string;
};
