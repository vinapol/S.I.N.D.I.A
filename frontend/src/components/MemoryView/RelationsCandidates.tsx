import type { useMemory } from "../../hooks/useMemory";
import "./RelationsCandidates.css";

type Mem = ReturnType<typeof useMemory>;

const KIND_LABEL: Record<string, string> = {
  subset: "⊆",
  instance: "∈",
  pair: "R",
};

export function RelationsCandidates({ mem }: { mem: Mem }) {
  const total = mem.candidatesTotal;
  const pageSize = mem.candidatesPageSize;
  const page = mem.candidatesPage;
  const pageCount = Math.max(1, Math.ceil(Math.max(total, 1) / pageSize));
  const from = total === 0 ? 0 : page * pageSize + 1;
  const to = Math.min(total, (page + 1) * pageSize);

  return (
    <section className="rel-cands">
      <h3 className="rel-cands-title">
        À valider
        <span className="rel-cands-count">{total}</span>
      </h3>
      <p className="rel-cands-sub">
        Relations proposées d'après les faits. Les redondantes (support ≥ seuil,
        source fiable, jamais rejetées) peuvent entrer automatiquement — revue
        via auto-accept.
      </p>
      {mem.candidates.length === 0 ? (
        <p className="rel-cands-empty">
          Aucune candidate en attente. Lance l'errance (panneau Système) pour
          en générer depuis le code.
        </p>
      ) : (
        <>
          <ul className="rel-cands-list">
            {mem.candidates.map((c) => (
              <li key={c.id} className="rel-cand">
                <span className="rel-cand-kind">
                  {KIND_LABEL[c.kind] ?? c.kind}
                </span>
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
                {(c.support ?? 1) > 1 ? (
                  <span
                    className="rel-cand-support"
                    title="Occurrences observées"
                  >
                    ×{c.support}
                  </span>
                ) : null}
                {c.source && c.source !== "user" ? (
                  <span
                    className="rel-cand-source"
                    title={`Source : ${c.source}`}
                  >
                    {c.source
                      .replace(/^doc:/, "📄 ")
                      .replace(/^web:/, "🌐 ")
                      .replace(/^code:/, "⌘ ")
                      .replace(/^consolidation:/, "☾ ")}
                  </span>
                ) : null}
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

          {total > pageSize ? (
            <nav className="rel-cands-pager" aria-label="Pagination candidates">
              <button
                type="button"
                className="rel-cand-btn"
                disabled={mem.busy || page <= 0}
                onClick={() => mem.setCandidatesPage(page - 1)}
              >
                ← Préc.
              </button>
              <span className="rel-cands-pager-meta">
                {from}–{to} / {total}
                <span className="rel-cands-pager-page">
                  {" "}
                  · p. {page + 1}/{pageCount}
                </span>
              </span>
              <button
                type="button"
                className="rel-cand-btn"
                disabled={mem.busy || page >= pageCount - 1}
                onClick={() => mem.setCandidatesPage(page + 1)}
              >
                Suiv. →
              </button>
            </nav>
          ) : null}
        </>
      )}
    </section>
  );
}
