import type {
  DeclRel,
  InstanceRel,
  PairRel,
  SetOpRel,
  SubsetRel,
} from "../../api/memory";
import { DeclRows } from "./DeclRows";
import { InstanceRows } from "./InstanceRows";
import { OpRows } from "./OpRows";
import { PairRows } from "./PairRows";
import { SubsetRows } from "./SubsetRows";
import "./RelationList.css";

type Props = {
  subsets: SubsetRel[];
  instances: InstanceRel[];
  setOps: SetOpRel[];
  decls: DeclRel[];
  pairs: PairRel[];
  busy?: boolean;
  onDeleteSubset: (child: string, parent: string) => void;
  onDeleteInstance: (element: string, setName: string) => void;
  onDeleteSetOp: (result: string) => void;
  onDeleteDecl: (name: string) => void;
  onDeletePair: (rel: string, a: string, b: string) => void;
};

export function RelationList(p: Props) {
  return (
    <div className="rel-list">
      <h3>⊆ · ∈</h3>
      <SubsetRows subsets={p.subsets} busy={p.busy} onDelete={p.onDeleteSubset} />
      <h3>∈ avec poids</h3>
      <InstanceRows instances={p.instances} busy={p.busy} onDelete={p.onDeleteInstance} />
      <h3>∪ ∩ ∖ ×</h3>
      <OpRows ops={p.setOps} busy={p.busy} onDelete={p.onDeleteSetOp} />
      <h3>R ⊆ A × B</h3>
      <DeclRows decls={p.decls} busy={p.busy} onDelete={p.onDeleteDecl} />
      <PairRows pairs={p.pairs} busy={p.busy} onDelete={p.onDeletePair} />
    </div>
  );
}
