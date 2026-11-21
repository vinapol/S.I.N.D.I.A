import ForceGraph3D from "3d-force-graph";
import { useEffect, useRef, useState } from "react";
import type { useMemory } from "../../hooks/useMemory";
import { buildGraph3D, type DerivedPayload, type Graph3DData } from "./graph3d";
import "./MemoryGraph3D.css";

type Mem = ReturnType<typeof useMemory>;

const COLORS = {
  set: "#7fb4ff",
  element: "#ffc46b",
  pair: "#c792ea",
  linkStored: "#5a6b82",
  linkDerived: "#48a37a",
  linkOp: "#e5734a",
};

export function MemoryGraph3D({ mem }: { mem: Mem }) {
  const boxRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<any>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let dead = false;

    async function build() {
      let derived: DerivedPayload | null = null;
      try {
        const res = await fetch("/memory/derived?cap=500");
        if (res.ok) derived = (await res.json()) as DerivedPayload;
      } catch {
        derived = null;
      }
      if (dead) return;

      const data: Graph3DData = buildGraph3D(
        {
          subsets: mem.subsets,
          instances: mem.instances,
          setOps: mem.setOps,
          decls: mem.decls,
          pairs: mem.pairs,
        },
        derived,
      );

      const box = boxRef.current;
      if (!box) return;
      // Recréation propre à chaque jeu de données
      box.replaceChildren();
      const Graph = ForceGraph3D()(box)
        .backgroundColor("rgba(0,0,0,0)")
        .graphData(data)
        .width(box.clientWidth)
        .height(Math.max(420, Math.min(620, box.clientHeight || 520)))
        .nodeColor((n: any) => n.color)
        .nodeLabel((n: any) => {
          const kind =
            n.kind === "set" ? "ensemble" : n.kind === "pair" ? "paire" : "élément";
          return `${n.id} — ${kind}`;
        })
        .nodeVal((n: any) => (n.kind === "set" ? 4 : 2))
        .linkColor((l: any) =>
          l.kind === "op" ? COLORS.linkOp : l.derived ? COLORS.linkDerived : COLORS.linkStored,
        )
        .linkLabel((l: any) => l.label ?? "")
        .linkWidth((l: any) => (l.kind === "op" ? 2 : l.derived ? 0.6 : 1))
        .linkDirectionalArrowLength(4)
        .linkDirectionalArrowRelPos(1);

      graphRef.current = Graph;
    }

    void build().catch((e) => setError(e instanceof Error ? e.message : String(e)));

    function onResize() {
      const box = boxRef.current;
      if (box && graphRef.current) {
        graphRef.current
          .width(box.clientWidth)
          .height(Math.max(420, Math.min(620, box.clientHeight || 520)));
      }
    }
    window.addEventListener("resize", onResize);

    return () => {
      dead = true;
      window.removeEventListener("resize", onResize);
      graphRef.current?._destructor?.();
      graphRef.current = null;
    };
  }, [mem.subsets, mem.instances, mem.setOps, mem.decls, mem.pairs]);

  return (
    <div className="g3d">
      {error ? <p className="g3d-error">Graphe 3D : {error}</p> : null}
      <div className="g3d-legend">
        <span><i style={{ background: COLORS.set }} /> ensemble</span>
        <span><i style={{ background: COLORS.element }} /> élément</span>
        <span><i style={{ background: COLORS.linkOp }} /> ∪ ∩ ∖ ×</span>
        <span><i style={{ background: COLORS.linkDerived }} /> déduit</span>
      </div>
      <div ref={boxRef} className="g3d-box" />
    </div>
  );
}
