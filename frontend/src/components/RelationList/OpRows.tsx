import type { SetOpRel } from "../../api/memory";
import { GhostButton } from "../GhostButton/GhostButton";

const GLYPH: Record<string, string> = {
  union: "∪",
  intersection: "∩",
  difference: "∖",
  product: "×",
};

type Props = {
  ops: SetOpRel[];
  busy?: boolean;
  onDelete: (result: string) => void;
};

export function OpRows({ ops, busy, onDelete }: Props) {
  if (!ops.length) return <p className="rel-empty">Aucun</p>;
  return (
    <>
      {ops.map((r) => (
        <div key={r.result} className="rel-row">
          <span>
            <strong>{r.result}</strong> = {r.left} {GLYPH[r.op] ?? r.op} {r.right}
          </span>
          <GhostButton danger disabled={busy} onClick={() => onDelete(r.result)}>
            ×
          </GhostButton>
        </div>
      ))}
    </>
  );
}
