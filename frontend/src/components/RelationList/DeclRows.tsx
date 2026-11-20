import type { DeclRel } from "../../api/memory";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  decls: DeclRel[];
  busy?: boolean;
  onDelete: (name: string) => void;
};

export function DeclRows({ decls, busy, onDelete }: Props) {
  if (!decls.length) return <p className="rel-empty">Aucun</p>;
  return (
    <>
      {decls.map((r) => (
        <div key={r.name} className="rel-row">
          <span>
            <strong>{r.name}</strong> ⊆ {r.domain} × {r.codomain}
          </span>
          <GhostButton danger disabled={busy} onClick={() => onDelete(r.name)}>
            ×
          </GhostButton>
        </div>
      ))}
    </>
  );
}
