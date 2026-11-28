import ForceGraph3D from "3d-force-graph";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { useMemory } from "../../hooks/useMemory";
import { HandCameraOverlay } from "../HandTracking/HandCameraOverlay";
import { FaceCameraOverlay } from "../HandTracking/FaceCameraOverlay";
import { applyHandCamera } from "../../lib/handTracking/applyHandCamera";
import type { GestureFrame } from "../../lib/handTracking/gestures";
import {
  buildGraph3D,
  DOMAIN_COLORS,
  LINK_COLORS,
  type DerivedPayload,
  type Graph3DData,
  type NodeDomain,
} from "./graph3d";
import "./MemoryGraph3D.css";

type Mem = ReturnType<typeof useMemory>;

const DOMAIN_LABEL: Record<NodeDomain, string> = {
  ensemble: "ensemble (⊆)",
  monde: "monde",
  code: "code",
  relation: "relation R",
  mixte: "mixte",
};

/** Empreinte stable du graphe stocké — évite de recréer le 3D si le contenu n'a pas changé. */
function relationsSignature(mem: Mem): string {
  return JSON.stringify({
    s: mem.subsets.map((r) => [r.child, r.parent]),
    i: mem.instances.map((r) => [r.element, r.set_name]),
    o: mem.setOps.map((r) => [r.result, r.op, r.left, r.right]),
    d: mem.decls.map((r) => [r.name, r.domain, r.codomain]),
    p: mem.pairs.map((r) => [r.rel_name, r.left_el, r.right_el]),
  });
}

export function MemoryGraph3D({ mem }: { mem: Mem }) {
  const boxRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<any>(null);
  const sigRef = useRef<string>("");
  const [error, setError] = useState<string | null>(null);
  const [handsOn, setHandsOn] = useState(false);
  const [faceOn, setFaceOn] = useState(false);
  const signature = useMemo(
    () => relationsSignature(mem),
    [mem.subsets, mem.instances, mem.setOps, mem.decls, mem.pairs],
  );

  const onHandFrame = useCallback((frame: GestureFrame) => {
    applyHandCamera(graphRef.current, frame);
  }, []);

  useEffect(() => {
    if (signature === sigRef.current && graphRef.current) {
      return;
    }
    sigRef.current = signature;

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

      graphRef.current?._destructor?.();
      graphRef.current = null;
      box.replaceChildren();

      const Graph = ForceGraph3D()(box)
        .backgroundColor("rgba(0,0,0,0)")
        .graphData(data)
        .width(box.clientWidth)
        .height(Math.max(420, Math.min(620, box.clientHeight || 520)))
        .nodeColor((n: any) => n.color)
        .nodeLabel((n: any) => {
          const domain = DOMAIN_LABEL[n.domain as NodeDomain] ?? n.domain;
          return `${n.id} — ${domain}`;
        })
        .nodeVal((n: any) => (n.kind === "set" ? 4 : 2))
        .linkColor((l: any) => {
          if (l.kind === "op") return LINK_COLORS.op;
          if (l.derived) return LINK_COLORS.derived;
          if (l.domain === "code") return LINK_COLORS.code;
          if (l.domain === "monde" || l.domain === "ensemble") {
            return LINK_COLORS.monde;
          }
          return LINK_COLORS.stored;
        })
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);

  return (
    <div className="g3d">
      {error ? <p className="g3d-error">Graphe 3D : {error}</p> : null}
      <div className="g3d-legend">
        <span>
          <i style={{ background: DOMAIN_COLORS.ensemble }} /> ensemble (⊆)
        </span>
        <span>
          <i style={{ background: DOMAIN_COLORS.monde }} /> monde
        </span>
        <span>
          <i style={{ background: DOMAIN_COLORS.code }} /> code
        </span>
        <span>
          <i style={{ background: DOMAIN_COLORS.relation }} /> relation R
        </span>
        <span>
          <i style={{ background: DOMAIN_COLORS.mixte }} /> mixte
        </span>
        <span>
          <i style={{ background: LINK_COLORS.derived }} /> déduit
        </span>
      </div>
      <div className="g3d-stage">
        <div ref={boxRef} className="g3d-box" />
        <div className="g3d-overlays">
          <HandCameraOverlay
            enabled={handsOn}
            onToggle={(on) => {
              setHandsOn(on);
              if (on) setFaceOn(false);
            }}
            onFrame={onHandFrame}
          />
          <FaceCameraOverlay
            enabled={faceOn}
            onToggle={(on) => {
              setFaceOn(on);
              if (on) setHandsOn(false);
            }}
            onGraphLinked={() => void mem.refresh()}
          />
        </div>
      </div>
    </div>
  );
}
