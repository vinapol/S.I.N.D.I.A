import { useEffect, useMemo, useState } from "react";
import type { Fact } from "../../api/memoryTypes";
import type { useMemory } from "../../hooks/useMemory";
import { FactAdd } from "../FactAdd/FactAdd";
import { FactRow } from "../FactRow/FactRow";
import "./MemoryFacts.filters.css";

type Mem = ReturnType<typeof useMemory>;

const PROVENANCE_CHIPS: { id: string; label: string }[] = [
  { id: "user", label: "Moi" },
  { id: "doc", label: "Docs" },
  { id: "web", label: "Web" },
  { id: "code", label: "Code" },
  { id: "machine", label: "Machine" },
  { id: "causal", label: "Causal" },
  { id: "all", label: "Tout" },
];

const PROV_LABEL: Record<string, string> = {
  user: "Moi",
  doc: "Docs",
  web: "Web",
  code: "Code",
  machine: "Machine",
  causal: "Causal",
  consolidation: "Consolidation",
  graphe: "Graphe",
};

const PROV_ORDER = [
  "user",
  "doc",
  "web",
  "code",
  "machine",
  "causal",
  "consolidation",
  "graphe",
];

function groupFacts(facts: Fact[]): { key: string; label: string; items: Fact[] }[] {
  const buckets = new Map<string, Fact[]>();
  for (const f of facts) {
    const key = f.provenance || "user";
    const list = buckets.get(key) || [];
    list.push(f);
    buckets.set(key, list);
  }
  const keys = [
    ...PROV_ORDER.filter((k) => buckets.has(k)),
    ...[...buckets.keys()].filter((k) => !PROV_ORDER.includes(k)).sort(),
  ];
  return keys.map((key) => ({
    key,
    label: PROV_LABEL[key] || key,
    items: buckets.get(key) || [],
  }));
}

export function MemoryFacts({ mem }: { mem: Mem }) {
  const [qDraft, setQDraft] = useState(mem.factsFilter.q || "");
  const prov = mem.factsFilter.provenance || "user";
  const sort = mem.factsFilter.sort || "recent";

  const setFactsFilter = mem.setFactsFilter;
  useEffect(() => {
    const t = window.setTimeout(() => {
      setFactsFilter((p) => (p.q === qDraft ? p : { ...p, q: qDraft }));
    }, 280);
    return () => window.clearTimeout(t);
  }, [qDraft, setFactsFilter]);

  const groups = useMemo(() => {
    if (prov !== "all") return null;
    return groupFacts(mem.facts);
  }, [mem.facts, prov]);

  return (
    <section className="mem-section">
      <h2>Faits</h2>

      <div className="fact-toolbar">
        <input
          className="fact-search"
          type="search"
          placeholder="Chercher un souvenir…"
          value={qDraft}
          onChange={(e) => setQDraft(e.target.value)}
          aria-label="Rechercher dans la mémoire"
        />
        <div className="fact-sort" role="group" aria-label="Tri">
          <button
            type="button"
            className={sort === "recent" ? "is-on" : ""}
            onClick={() => mem.setFactsFilter((p) => ({ ...p, sort: "recent" }))}
          >
            Récent
          </button>
          <button
            type="button"
            className={sort === "confidence" ? "is-on" : ""}
            onClick={() =>
              mem.setFactsFilter((p) => ({ ...p, sort: "confidence" }))
            }
          >
            Confiance
          </button>
        </div>
      </div>

      <div className="fact-filters" role="group" aria-label="Provenance">
        {PROVENANCE_CHIPS.map((c) => (
          <button
            key={c.id}
            type="button"
            className={prov === c.id ? "is-on" : ""}
            onClick={() =>
              mem.setFactsFilter((p) => ({ ...p, provenance: c.id }))
            }
          >
            {c.label}
          </button>
        ))}
        <button
          type="button"
          className={mem.factsFilter.includeExpired ? "is-on" : ""}
          onClick={() =>
            mem.setFactsFilter((p) => ({
              ...p,
              includeExpired: !p.includeExpired,
            }))
          }
        >
          historique
        </button>
        <button
          type="button"
          className={mem.factsFilter.onlyConflicts ? "is-on" : ""}
          onClick={() =>
            mem.setFactsFilter((p) => ({
              ...p,
              onlyConflicts: !p.onlyConflicts,
            }))
          }
        >
          conflits
        </button>
      </div>

      <p className="fact-count">
        {mem.facts.length} souvenir{mem.facts.length === 1 ? "" : "s"}
        {prov === "user" ? " · te concernant" : ""}
        {qDraft.trim() ? ` · « ${qDraft.trim()} »` : ""}
      </p>

      <FactAdd busy={mem.busy} onAdd={(c) => void mem.addFact(c)} />

      <div className="mem-facts">
        {mem.facts.length === 0 ? (
          <p className="mem-empty">
            Aucun souvenir ici. Change de filtre ou ajoute un fait.
          </p>
        ) : groups ? (
          groups.map((g) => (
            <div key={g.key} className="fact-group">
              <h3 className="fact-group-title">
                {g.label}
                <span>{g.items.length}</span>
              </h3>
              {g.items.map((f) => (
                <FactRow
                  key={f.id}
                  fact={f}
                  busy={mem.busy}
                  onSave={(id, c) => void mem.saveFact(id, c)}
                  onDelete={(id) => void mem.removeFact(id)}
                  onResolve={(id) => void mem.resolveFact(id)}
                />
              ))}
            </div>
          ))
        ) : (
          mem.facts.map((f) => (
            <FactRow
              key={f.id}
              fact={f}
              busy={mem.busy}
              onSave={(id, c) => void mem.saveFact(id, c)}
              onDelete={(id) => void mem.removeFact(id)}
              onResolve={(id) => void mem.resolveFact(id)}
            />
          ))
        )}
      </div>
    </section>
  );
}
