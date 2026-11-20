import type { InstanceRel } from "../../api/memory";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  instances: InstanceRel[];
  busy?: boolean;
  onDelete: (element: string, setName: string) => void;
};

export function InstanceRows({ instances, busy, onDelete }: Props) {
  if (!instances.length) return <p className="rel-empty">Aucun</p>;
  return (
    <>
      {instances.map((r) => (
        <div key={`${r.element}|${r.set_name}`} className="rel-row">
          <span>
            <strong>{r.element}</strong> ∈ {r.set_name}
          </span>
          <GhostButton
            danger
            disabled={busy}
            onClick={() => onDelete(r.element, r.set_name)}
          >
            ×
          </GhostButton>
        </div>
      ))}
    </>
  );
}
