import type { Fact } from "../../api/memoryTypes";
import { confiancePct, formatDateFr } from "../../lib/dates";
import { PROJECT_PROVENANCE } from "../../lib/identity";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  fact: Fact;
  busy?: boolean;
  onEdit: () => void;
  onDelete: () => void;
  onResolve: () => void;
};

const PROV_SHORT: Record<string, string> = {
  ...(PROJECT_PROVENANCE ? { [PROJECT_PROVENANCE]: PROJECT_PROVENANCE } : {}),
  user: "Moi",
  doc: "Doc",
  web: "Web",
  code: "Code",
  machine: "Machine",
  causal: "Causal",
  consolidation: "Conso.",
  graphe: "Graphe",
};

export function FactRowView({ fact, busy, onEdit, onDelete, onResolve }: Props) {
  const retracte = !!fact.valid_until && fact.valid_until < new Date().toISOString();
  const prov = fact.provenance || "user";
  return (
    <article className={`fact-row${fact.conflit ? " fact-conflict" : ""}`}>
      <div className="fact-head">
        <p className="fact-content">{fact.content}</p>
        <span className={`fact-prov fact-prov-${prov}`}>
          {PROV_SHORT[prov] || prov}
        </span>
        {fact.conflit && <span className="fact-badge">conflit</span>}
      </div>
      <div className="fact-meta">
        <span title={fact.source}>{fact.source ?? "source ?"}</span>
        <span>conf. {confiancePct(fact.confiance)}</span>
        {fact.updated_at || fact.created_at ? (
          <span>
            {formatDateFr(fact.updated_at || fact.created_at || "")}
          </span>
        ) : null}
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
