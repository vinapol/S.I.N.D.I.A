import type { Fact } from "../../api/memory";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  fact: Fact;
  busy?: boolean;
  onEdit: () => void;
  onDelete: () => void;
};

export function FactRowView({ fact, busy, onEdit, onDelete }: Props) {
  return (
    <article className="fact-row">
      <p className="fact-content">{fact.content}</p>
      <div className="fact-actions">
        <GhostButton disabled={busy} onClick={onEdit}>
          Éditer
        </GhostButton>
        <GhostButton danger disabled={busy} onClick={onDelete}>
          ×
        </GhostButton>
      </div>
    </article>
  );
}
