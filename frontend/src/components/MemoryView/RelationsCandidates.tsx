import { useMemo, useState } from "react";
import type { RelationCandidate } from "../../api/candidates";
import type { useMemory } from "../../hooks/useMemory";
import "./RelationsCandidates.css";

type Mem = ReturnType<typeof useMemory>;

const KIND_LABEL: Record<string, string> = {
  subset: "⊆",
  instance: "∈",
  pair: "R",
};

type SortOpt =
  | "recent"
  | "support"
  | "kind"
  | "source"
  | "alpha";

type FilterOpt =
  | "all"
  | "subset"
  | "instance"
  | "pair"
  | "web"
  | "code"
  | "doc"
  | "user";

const SORT_OPTIONS: { id: SortOpt; label: string }[] = [
  { id: "recent", label: "Plus récentes" },
  { id: "support", label: "Support (×)" },
  { id: "kind", label: "Type (⊆ / ∈ / R)" },
  { id: "source", label: "Source" },
  { id: "alpha", label: "Alphabétique" },
];

const FILTER_OPTIONS: { id: FilterOpt; label: string }[] = [
  { id: "all", label: "Toutes" },
  { id: "subset", label: "Sous-ensembles ⊆" },
  { id: "instance", label: "Instances ∈" },
  { id: "pair", label: "Paires R" },
  { id: "web", label: "Source web" },
  { id: "code", label: "Source code" },
  { id: "doc", label: "Source doc" },
  { id: "user", label: "Source user" },
];

function sourceBucket(src: string | undefined): FilterOpt {
  const s = (src || "user").toLowerCase();
  if (s.startsWith("web:")) return "web";
  if (s.startsWith("code:")) return "code";
  if (s.startsWith("doc:")) return "doc";
  return "user";
}

function sortCandidates(list: RelationCandidate[], sort: SortOpt): RelationCandidate[] {
  const out = [...list];
  out.sort((a, b) => {
    if (sort === "support") {
      return (b.support ?? 1) - (a.support ?? 1);
    }
    if (sort === "kind") {
      return (a.kind || "").localeCompare(b.kind || "") ||
        (a.gauche || "").localeCompare(b.gauche || "");
    }
    if (sort === "source") {
      return (a.source || "").localeCompare(b.source || "");
    }
    if (sort === "alpha") {
      const la = `${a.gauche} ${a.rel} ${a.droite}`;
      const lb = `${b.gauche} ${b.rel} ${b.droite}`;
      return la.localeCompare(lb, "fr");
    }
    // recent — API already recent-ish; keep order, fallback by created_at
    return String(b.created_at || "").localeCompare(String(a.created_at || ""));
  });
  return out;
}

function filterCandidates(
  list: RelationCandidate[],
  filter: FilterOpt,
): RelationCandidate[] {
  if (filter === "all") return list;
  if (filter === "subset" || filter === "instance" || filter === "pair") {
    return list.filter((c) => c.kind === filter);
  }
  return list.filter((c) => sourceBucket(c.source) === filter);
}

export function RelationsCandidates({ mem }: { mem: Mem }) {
  const [sort, setSort] = useState<SortOpt>("recent");
  const [filter, setFilter] = useState<FilterOpt>("all");
  const total = mem.candidatesTotal;
  const pageSize = mem.candidatesPageSize;
  const page = mem.candidatesPage;
  const pageCount = Math.max(1, Math.ceil(Math.max(total, 1) / pageSize));
  const from = total === 0 ? 0 : page * pageSize + 1;
  const to = Math.min(total, (page + 1) * pageSize);

  const visible = useMemo(
    () => sortCandidates(filterCandidates(mem.candidates, filter), sort),
    [mem.candidates, filter, sort],
  );

  return (
    <section className="rel-cands">
      <h3 className="rel-cands-title">
        À valider
        <span className="rel-cands-count">{total}</span>
      </h3>
      <p className="rel-cands-sub">
        Relations proposées d&apos;après les faits. Filtre et trie avant
        d&apos;accepter.
      </p>

      <div className="rel-cands-toolbar">
        <label className="rel-cands-select-wrap">
          <span>Filtrer</span>
          <select
            className="rel-cands-select"
            value={filter}
            onChange={(e) => setFilter(e.target.value as FilterOpt)}
            aria-label="Filtrer les candidates"
          >
            {FILTER_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        <label className="rel-cands-select-wrap">
          <span>Trier</span>
          <select
            className="rel-cands-select"
            value={sort}
            onChange={(e) => setSort(e.target.value as SortOpt)}
            aria-label="Trier les candidates"
          >
            {SORT_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
        {filter !== "all" || sort !== "recent" ? (
          <span className="rel-cands-toolbar-meta">
            {visible.length} affichée{visible.length > 1 ? "s" : ""}
            {filter !== "all" ? ` · page` : ""}
          </span>
        ) : null}
      </div>

      {mem.candidates.length === 0 ? (
        <p className="rel-cands-empty">
          Aucune candidate en attente. Errance code ou lecture web (offres,
          docs) pour en proposer.
        </p>
      ) : visible.length === 0 ? (
        <p className="rel-cands-empty">
          Aucune candidate pour ce filtre sur la page courante.
        </p>
      ) : (
        <>
          <ul className="rel-cands-list">
            {visible.map((c) => (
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
                      .replace(/^doc:/, "doc:")
                      .replace(/^web:/, "web:")
                      .replace(/^code:/, "code:")
                      .replace(/^consolidation:/, "cons:")}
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
