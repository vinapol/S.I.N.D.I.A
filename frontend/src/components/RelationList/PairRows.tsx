import type { PairRel } from "../../api/memory";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  pairs: PairRel[];
  busy?: boolean;
  onDelete: (rel: string, a: string, b: string) => void;
};

export function PairRows({ pairs, busy, onDelete }: Props) {
  if (!pairs.length) return <p className="rel-empty">Aucun</p>;
  return (
    <>
      {pairs.map((r) => (
        <div key={`${r.rel_name}|${r.left_el}|${r.right_el}`} className="rel-row">
          <span>
            ({r.left_el}, {r.right_el}) ∈ <strong>{r.rel_name}</strong>
          </span>
          <GhostButton
            danger
            disabled={busy}
            onClick={() => onDelete(r.rel_name, r.left_el, r.right_el)}
          >
            ×
          </GhostButton>
        </div>
      ))}
    </>
  );
}
