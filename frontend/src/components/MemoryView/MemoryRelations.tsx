import { useState } from "react";
import type { useMemory } from "../../hooks/useMemory";
import { MemoryGraph3D } from "./MemoryGraph3D";
import { RelationAdd } from "../RelationAdd/RelationAdd";
import { RelationList } from "../RelationList/RelationList";
import { RelationsCandidates } from "./RelationsCandidates";
import "./MemoryRelationsToggle.css";

type Mem = ReturnType<typeof useMemory>;

export function MemoryRelations({ mem }: { mem: Mem }) {
  const [view, setView] = useState<"list" | "graph3d">("graph3d");

  return (
    <section className="mem-section">
      <h2>Relations</h2>
      <RelationsCandidates mem={mem} />
      <div className="mem-rel-toggle">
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
      </div>
      {view === "graph3d" ? (
        <MemoryGraph3D mem={mem} />
      ) : (
        <>
          <RelationAdd
            busy={mem.busy}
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
