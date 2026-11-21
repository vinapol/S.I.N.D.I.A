import type { useMemory } from "../../hooks/useMemory";
import { FactAdd } from "../FactAdd/FactAdd";
import { FactRow } from "../FactRow/FactRow";
import "./MemoryFacts.filters.css";

type Mem = ReturnType<typeof useMemory>;

export function MemoryFacts({ mem }: { mem: Mem }) {
  return (
    <section className="mem-section">
      <h2>Faits</h2>
      <div className="fact-filters">
        <button
          type="button"
          className={mem.factsFilter.includeExpired ? "is-on" : ""}
          onClick={() => mem.setFactsFilter((p) => ({ ...p, includeExpired: !p.includeExpired }))}
        >
          historique
        </button>
        <button
          type="button"
          className={mem.factsFilter.onlyConflicts ? "is-on" : ""}
          onClick={() => mem.setFactsFilter((p) => ({ ...p, onlyConflicts: !p.onlyConflicts }))}
        >
          conflits seuls
        </button>
      </div>
      <FactAdd busy={mem.busy} onAdd={(c) => void mem.addFact(c)} />
      <div className="mem-facts">
        {mem.facts.length === 0 ? (
          <p className="mem-empty">Aucun fait enregistré.</p>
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
