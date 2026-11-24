import { useEffect, useState } from "react";
import type { useMemory } from "../../hooks/useMemory";
import { MemoryGraph3D } from "./MemoryGraph3D";
import { MemorySymbols } from "./MemorySymbols";
import { RelationAdd } from "../RelationAdd/RelationAdd";
import { RelationList } from "../RelationList/RelationList";
import { RelationsCandidates } from "./RelationsCandidates";
import "./MemoryRelationsToggle.css";

type Mem = ReturnType<typeof useMemory>;

// Relations « existantes » pour le choix de R d'un pair : noms déclarés
// (relation_decls) + rel déjà utilisés par des pairs écrits.
function nomsRelations(mem: Mem): string[] {
  const noms = new Set<string>();
  for (const d of mem.decls) {
    if (d.name) noms.add(d.name);
  }
  for (const r of mem.pairs) {
    if (r.rel_name) noms.add(r.rel_name);
  }
  return [...noms];
}

export function MemoryRelations({ mem }: { mem: Mem }) {
  const [view, setView] = useState<"validate" | "graph3d" | "list" | "symbols">(
    "validate",
  );
  const pending = mem.candidatesTotal;

  // Poll léger UNIQUEMENT sur « À valider » — ne touche pas aux relations du graphe
  useEffect(() => {
    if (view !== "validate") return;
    void mem.refreshCandidates();
    const id = setInterval(() => {
      void mem.refreshCandidates();
    }, 8000);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, mem.refreshCandidates]);

  return (
    <section className="mem-section">
      <h2>Relations</h2>
      <div className="mem-rel-toggle">
        <button
          type="button"
          className={view === "validate" ? "is-on" : ""}
          onClick={() => setView("validate")}
        >
          À valider
          {pending > 0 ? (
            <span className="mem-rel-badge">{pending}</span>
          ) : null}
        </button>
        <button
          type="button"
          className={view === "graph3d" ? "is-on" : ""}
          onClick={() => setView("graph3d")}
        >
          Graphe 3D
        </button>
        <button
          type="button"
          className={view === "list" ? "is-on" : ""}
          onClick={() => setView("list")}
        >
          Liste
        </button>
        <button
          type="button"
          className={view === "symbols" ? "is-on" : ""}
          onClick={() => setView("symbols")}
        >
          Éléments
        </button>
      </div>
      {view === "validate" ? (
        <RelationsCandidates mem={mem} />
      ) : view === "graph3d" ? (
        <MemoryGraph3D mem={mem} />
      ) : view === "symbols" ? (
        <MemorySymbols mem={mem} />
      ) : (
        <>
          <RelationAdd
            busy={mem.busy}
            relationNames={nomsRelations(mem)}
            onSubset={(c, p) => void mem.addSubset(c, p)}
            onInstance={(e, s) => void mem.addInstance(e, s)}
            onSetOp={(r, op, l, ri) => void mem.addSetOp(r, op, l, ri)}
            onDecl={(n, d, c) => void mem.addDecl(n, d, c)}
            onPair={(r, a, b) => void mem.addPair(r, a, b)}
          />
          <RelationList
            subsets={mem.subsets}
            instances={mem.instances}
            setOps={mem.setOps}
            decls={mem.decls}
            pairs={mem.pairs}
            busy={mem.busy}
            onDeleteSubset={(c, p) => void mem.removeSubset(c, p)}
            onDeleteInstance={(e, s) => void mem.removeInstance(e, s)}
            onDeleteSetOp={(r) => void mem.removeSetOp(r)}
            onDeleteDecl={(n) => void mem.removeDecl(n)}
            onDeletePair={(r, a, b) => void mem.removePair(r, a, b)}
          />
        </>
      )}
    </section>
  );
}
