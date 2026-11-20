import type {
  DeclRel,
  InstanceRel,
  PairRel,
  SetOpRel,
  SubsetRel,
} from "../../api/memory";

type Props = {
  subsets: SubsetRel[];
  instances: InstanceRel[];
  setOps?: SetOpRel[];
  decls?: DeclRel[];
  pairs?: PairRel[];
};

const GLYPH: Record<string, string> = {
  union: "∪", intersection: "∩", difference: "∖", product: "×",
};

export function SideListRelations(p: Props) {
  const rows = [
    ...p.subsets.map((r) => `${r.child} ⊆ ${r.parent}`),
    ...p.instances.map((r) => `${r.element} ∈ ${r.set_name}`),
    ...(p.setOps ?? []).map(
      (r) => `${r.result} = ${r.left} ${GLYPH[r.op] ?? r.op} ${r.right}`,
    ),
    ...(p.decls ?? []).map((r) => `${r.name} ⊆ ${r.domain} × ${r.codomain}`),
    ...(p.pairs ?? []).map(
      (r) => `(${r.left_el},${r.right_el}) ∈ ${r.rel_name}`,
    ),
  ];
  if (!rows.length) return <p className="side-empty">Aucune relation encore.</p>;
  return (
    <div className="side-list">
      {rows.slice(0, 80).map((text) => (
        <div key={text} className="side-row">
          <span className="side-item side-item-title" title={text}>{text}</span>
        </div>
      ))}
    </div>
  );
}
