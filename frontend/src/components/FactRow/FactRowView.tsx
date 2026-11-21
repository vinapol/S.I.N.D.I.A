import type { Fact } from "../../api/memoryTypes";
import { confiancePct, formatDateFr } from "../../lib/dates";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  fact: Fact;
  busy?: boolean;
  onEdit: () => void;
  onDelete: () => void;
  onResolve: () => void;
};

export function FactRowView({ fact, busy, onEdit, onDelete, onResolve }: Props) {
  const retracte = !!fact.valid_until && fact.valid_until < new Date().toISOString();
  return (
    <article className={`fact-row${fact.conflit ? " fact-conflict" : ""}`}>
      <div className="fact-head">
        <p className="fact-content">{fact.content}</p>
        {fact.conflit && <span className="fact-badge">conflit</span>}
      </div>
      <div className="fact-meta">
        <span>{fact.source ?? "source ?"}</span>
        <span>conf. {confiancePct(fact.confiance)}</span>
        {fact.valid_from ? <span>depuis {formatDateFr(fact.valid_from)}</span> : null}
        {fact.valid_until ? <span>jusqu'à {formatDateFr(fact.valid_until)}</span> : null}
        {retracte ? <span className="fact-expired">rétracté</span> : null}
      </div>
      <div className="fact-actions">
        {fact.conflit && (
          <GhostButton disabled={busy} onClick={onResolve}>
            Trancher
          </GhostButton>
        )}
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
