import { useEffect, useRef, useState } from "react";
import { getSystem, type SystemSnapshot } from "../../api/system";
import { AnchoredPanel } from "../AnchoredPanel/AnchoredPanel";
import "./SysPanel.css";

/** Jauge horizontale (0-100 %). */
function Gauge({ label, pct, detail }: { label: string; pct: number; detail: string }) {
  return (
    <div className="sys-gauge">
      <div className="sys-gauge-head">
        <span className="sys-gauge-label">{label}</span>
        <span className="sys-gauge-detail">{detail}</span>
      </div>
      <div className="sys-bar">
        <div
          className={`sys-bar-fill${pct >= 90 ? " sys-bar-hot" : pct >= 75 ? " sys-bar-warm" : ""}`}
          style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
        />
      </div>
    </div>
  );
}

export function SysPanel() {
  const [open, setOpen] = useState(false);
  const [snap, setSnap] = useState<SystemSnapshot | null>(null);
  const [error, setError] = useState("");
  const live = useRef(false);

  useEffect(() => {
    live.current = open;
    if (!open) return;
    async function poll() {
      if (!live.current) return;
      try {
        const s = await getSystem();
        if (live.current) {
          setSnap(s);
          setError("");
        }
      } catch (e) {
        if (live.current) setError(e instanceof Error ? e.message : "échec");
      }
    }
    poll();
    const id = setInterval(poll, 3000);
    return () => {
      live.current = false;
      clearInterval(id);
    };
  }, [open]);

  return (
    <section className="sys-panel">
      <button
        type="button"
        className="panel-trigger"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        Système
      </button>
      {open ? (
        <AnchoredPanel title="Machine" onClose={() => setOpen(false)}>
          {error ? <p className="tools-error">{error}</p> : null}
          {!snap && !error ? <p className="sys-loading">mesures…</p> : null}
          {snap ? (
            <div className="sys-body">
              <Gauge
                label={`CPU (${snap.n_cores} cœurs)`}
                pct={snap.cpu_pct}
                detail={`${snap.cpu_pct} %`}
              />
              {snap.cores_pct.length > 1 ? (
                <div className="sys-cores">
                  {snap.cores_pct.map((c, i) => (
                    <span
                      key={i}
                      className="sys-core"
                      title={`cœur ${i + 1} : ${c} %`}
                      style={{ opacity: 0.35 + (c / 100) * 0.65 }}
                    >
                      <span className="sys-core-fill" style={{ height: `${c}%` }} />
                    </span>
                  ))}
                </div>
              ) : null}
              <Gauge
                label="Mémoire"
                pct={snap.ram_pct}
                detail={`${snap.ram_used_gib} / ${snap.ram_total_gib} Gio`}
              />
              {snap.swap_pct > 0 ? (
                <Gauge label="Swap" pct={snap.swap_pct} detail={`${snap.swap_pct} %`} />
              ) : null}
              <Gauge
                label="Disque (~)"
                pct={snap.disk_pct}
                detail={`${snap.disk_used_gib} / ${snap.disk_total_gib} Gio`}
              />
              <p className="sys-meta">
                charge(5 min) {snap.load5} · uptime {snap.uptime_h} h
              </p>
              <details className="sys-top">
                <summary>processus les plus gourmands</summary>
                <ul>
                  {snap.top_mem.map((p) => (
                    <li key={p.pid}>
                      {p.name} <span className="sys-top-mem">{p.mem_pct} %</span>
                    </li>
                  ))}
                </ul>
              </details>
            </div>
          ) : null}
        </AnchoredPanel>
      ) : null}
    </section>
  );
}
