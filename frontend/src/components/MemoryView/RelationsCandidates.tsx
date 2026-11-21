import type { useMemory } from "../../hooks/useMemory";
import "./RelationsCandidates.css";

type Mem = ReturnType<typeof useMemory>;

const KIND_LABEL: Record<string, string> = {
  subset: "⊆",
  instance: "∈",
  pair: "R",
};

export function RelationsCandidates({ mem }: { mem: Mem }) {
  if (mem.candidates.length === 0) return null;

  return (
    <section className="rel-cands">
      <h3 className="rel-cands-title">
        À valider
        <span className="rel-cands-count">{mem.candidates.length}</span>
      </h3>
      <p className="rel-cands-sub">
        Relations que SINDIA propose d'après ses faits. Rien n'entre dans le
        graphe sans ton accord.
      </p>
      <ul className="rel-cands-list">
        {mem.candidates.map((c) => (
          <li key={c.id} className="rel-cand">
            <span className="rel-cand-kind">{KIND_LABEL[c.kind] ?? c.kind}</span>
            <span className="rel-cand-text">
              {c.kind === "pair" ? (
                <>
                  {c.gauche} <em>{c.rel}</em> {c.droite}
                </>
              ) : c.kind === "subset" ? (
                <>
                  {c.gauche} ⊆ {c.droite}
                </>
              ) : (
                <>
                  {c.gauche} ∈ {c.droite}
                </>
              )}
            </span>
            <span className="rel-cand-actions">
              <button
                type="button"
                className="rel-cand-btn ok"
                disabled={mem.busy}
                onClick={() => void mem.acceptCandidate(c.id)}
              >
                Accepter
              </button>
              <button
                type="button"
                className="rel-cand-btn ko"
                disabled={mem.busy}
                onClick={() => void mem.rejectCandidate(c.id)}
              >
                Rejeter
              </button>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
