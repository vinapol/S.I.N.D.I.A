import type { SubsetRel } from "../../api/memory";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  subsets: SubsetRel[];
  busy?: boolean;
  onDelete: (child: string, parent: string) => void;
};

export function SubsetRows({ subsets, busy, onDelete }: Props) {
  if (!subsets.length) return <p className="rel-empty">Aucun</p>;
  return (
    <>
      {subsets.map((r) => (
        <div key={`${r.child}|${r.parent}`} className="rel-row">
          <span>
            <strong>{r.child}</strong> ⊆ {r.parent}
          </span>
          <GhostButton
            danger
            disabled={busy}
            onClick={() => onDelete(r.child, r.parent)}
          >
            ×
          </GhostButton>
        </div>
      ))}
    </>
  );
}
