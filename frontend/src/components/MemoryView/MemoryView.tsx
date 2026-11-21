import type { useMemory } from "../../hooks/useMemory";
import { MemoryFacts } from "./MemoryFacts";
import { MemoryRelations } from "./MemoryRelations";
import "./MemoryView.css";

type Mem = ReturnType<typeof useMemory>;
type Mode = "facts" | "relations";

export function MemoryView({ mem, mode }: { mem: Mem; mode: Mode }) {
  const isFacts = mode === "facts";
  return (
    <div className="shell shell-memory">
      <header className="mem-top">
        <div>
          <h1 className="mem-title">{isFacts ? "Mémoire" : "Relations"}</h1>
          <p className="mem-sub">
            {isFacts
              ? "Faits partagés entre toutes les sessions"
              : "⊆ ∈ ∪ ∩ ∖ × et R ⊆ A × B"}
          </p>
        </div>
      </header>
      <div className="mem-body">
        {mem.error ? <p className="mem-error">{mem.error}</p> : null}
        {isFacts ? <MemoryFacts mem={mem} /> : <MemoryRelations mem={mem} />}
      </div>
    </div>
  );
}
