import type { useMemory } from "../hooks/useMemory";
import { PartsPanel } from "../components/Parts3D/PartsPanel";
import { PhysSandbox } from "../components/PhysSandbox/PhysSandbox";
import "./Parts3DPage.css";

type Mem = ReturnType<typeof useMemory>;

type Props = {
  mem: Mem;
  onBack: () => void;
};

export function Parts3DPage({ mem, onBack }: Props) {
  return (
    <div className="parts-page" role="main" aria-label="Atelier pièces 3D">
      <header className="parts-page-head">
        <button type="button" className="parts-page-back" onClick={onBack}>
          ← Workspace
        </button>
        <strong className="parts-page-title">Atelier · Pièces 3D</strong>
        <span className="parts-page-badge">scan · CAD · mesh · phys</span>
      </header>
      <div className="parts-page-body">
        <PartsPanel mem={mem} />
        <PhysSandbox />
      </div>
    </div>
  );
}
