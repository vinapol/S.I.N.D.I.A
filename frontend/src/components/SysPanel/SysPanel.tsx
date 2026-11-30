import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { getSystem, type SystemSnapshot } from "../../api/system";
import {
  deletePerceptionJob,
  getPerceptionJournal,
  runPerceptionNow,
  upsertMachineJob,
  type PerceptionJournal,
} from "../../api/perception";
import { AnchoredPanel } from "../AnchoredPanel/AnchoredPanel";
import { ActionQueue } from "../ActionQueue/ActionQueue";
import { CausalJournal } from "../CausalJournal/CausalJournal";
import { ExplorationPanel } from "../ExplorationPanel/ExplorationPanel";
import { ConsolidationPanel } from "../ConsolidationPanel/ConsolidationPanel";
import { WorldStatePanel } from "../WorldStatePanel/WorldStatePanel";
import { WorldPlansPanel } from "../WorldPlansPanel/WorldPlansPanel";
import { MailFollowPanel } from "../MailFollowPanel/MailFollowPanel";
import "./SysPanel.css";

type TabId = "machine" | "mails" | "monde" | "errance" | "causal";

const TABS: { id: TabId; label: string }[] = [
  { id: "machine", label: "Machine" },
  { id: "mails", label: "Mails" },
  { id: "monde", label: "Monde" },
  { id: "errance", label: "Exploration" },
  { id: "causal", label: "Causal" },
];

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

function heure(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "—"
    : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="sys-section">
      <h4 className="sys-section-title">{title}</h4>
      {children}
    </section>
  );
}

export function SysPanel() {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<TabId>("machine");
  const [snap, setSnap] = useState<SystemSnapshot | null>(null);
  const [journal, setJournal] = useState<PerceptionJournal | null>(null);
  const [busy, setBusy] = useState(false);
  const [formIntervalle, setFormIntervalle] = useState("5");
  const [formSeuilRam, setFormSeuilRam] = useState("90");
  const [formSeuilCpu, setFormSeuilCpu] = useState("95");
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
    async function pollJournal() {
      if (!live.current) return;
      try {
        const j = await getPerceptionJournal();
        if (live.current) setJournal(j);
      } catch {
        /* optionnel */
      }
    }
    poll();
    pollJournal();
    const id = setInterval(() => {
      poll();
      pollJournal();
    }, 3000);
    return () => {
      live.current = false;
      clearInterval(id);
    };
  }, [open]);

  async function onSubmitJob(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const seuils: Record<string, number> = {};
      const cpu = Number(formSeuilCpu);
      const ram = Number(formSeuilRam);
      if (Number.isFinite(cpu)) seuils.cpu_pct = cpu;
      if (Number.isFinite(ram)) seuils.ram_pct = ram;
      await upsertMachineJob(Math.max(10, Number(formIntervalle) * 60 || 300), seuils);
      setJournal(await getPerceptionJournal());
    } catch (err) {
      setError(err instanceof Error ? err.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onRunNow() {
    setBusy(true);
    try {
      await runPerceptionNow();
      setJournal(await getPerceptionJournal());
    } catch (err) {
      setError(err instanceof Error ? err.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onDeleteJob(jobId: string) {
    setBusy(true);
    try {
      await deletePerceptionJob(jobId);
      setJournal(await getPerceptionJournal());
    } catch (err) {
      setError(err instanceof Error ? err.message : "échec");
    } finally {
      setBusy(false);
    }
  }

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
        <AnchoredPanel title="Système" onClose={() => setOpen(false)}>
          {error ? <p className="tools-error">{error}</p> : null}
          <nav className="sys-tabs" aria-label="sections système">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                className={`sys-tab${tab === t.id ? " active" : ""}`}
                onClick={() => setTab(t.id)}
              >
                {t.label}
              </button>
            ))}
          </nav>

          <div className="sys-tab-body">
            {tab === "machine" ? (
              <div className="sys-body">
                {!snap && !error ? <p className="sys-loading">mesures…</p> : null}
                {snap ? (
                  <>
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
                  </>
                ) : null}

                <Section title="Perception">
                  {journal && journal.jobs.length > 0 ? (
                    <ul className="sys-jobs">
                      {journal.jobs.map((j) => (
                        <li key={j.id} className="sys-job">
                          <span className="sys-job-desc">
                            {j.capteur} · toutes les {Math.round(j.intervalle_s / 60)} min ·
                            dernier relevé {heure(j.dernier_run)}
                          </span>
                          <button
                            type="button"
                            className="sys-btn"
                            disabled={busy}
                            onClick={() => void onDeleteJob(j.id)}
                          >
                            supprimer
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="sys-job-empty">aucun job capteur configuré</p>
                  )}
                  <form className="sys-job-form" onSubmit={onSubmitJob}>
                    <label>
                      toutes les
                      <input
                        type="number"
                        min={1}
                        required
                        value={formIntervalle}
                        onChange={(e) => setFormIntervalle(e.target.value)}
                      />
                      min
                    </label>
                    <label>
                      ram &gt;
                      <input
                        type="number"
                        min={1}
                        max={100}
                        required
                        value={formSeuilRam}
                        onChange={(e) => setFormSeuilRam(e.target.value)}
                      />
                      %
                    </label>
                    <label>
                      cpu &gt;
                      <input
                        type="number"
                        min={1}
                        max={100}
                        required
                        value={formSeuilCpu}
                        onChange={(e) => setFormSeuilCpu(e.target.value)}
                      />
                      %
                    </label>
                    <button type="submit" className="sys-btn" disabled={busy}>
                      enregistrer
                    </button>
                    <button
                      type="button"
                      className="sys-btn"
                      disabled={busy}
                      onClick={() => void onRunNow()}
                    >
                      relever maintenant
                    </button>
                  </form>
                  {journal && journal.mesures.length > 0 ? (
                    <ul className="sys-mesures">
                      {journal.mesures.slice(0, 10).map((m) => (
                        <li key={m.id} className={m.anomalie ? "sys-mesure hot" : "sys-mesure"}>
                          <span>
                            {heure(m.mesure_at)} · {m.metrique} = {m.valeur} {m.unite}
                          </span>
                          <span className="sys-mesure-flag">{m.anomalie ? "anomalie" : ""}</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </Section>
              </div>
            ) : null}

            {tab === "mails" ? (
              <div className="sys-body">
                <MailFollowPanel />
              </div>
            ) : null}

            {tab === "monde" ? (
              <div className="sys-body">
                <Section title="État monde">
                  <WorldStatePanel />
                </Section>
                <Section title="Plans courts (HITL)">
                  <WorldPlansPanel />
                </Section>
              </div>
            ) : null}

            {tab === "errance" ? (
              <div className="sys-body">
                <Section title="Exploration">
                  <ExplorationPanel />
                </Section>
                <Section title="Consolidation">
                  <ConsolidationPanel />
                </Section>
              </div>
            ) : null}

            {tab === "causal" ? (
              <div className="sys-body">
                <Section title="Journal causal">
                  <CausalJournal />
                </Section>
                <Section title="Actions à valider">
                  <ActionQueue />
                </Section>
              </div>
            ) : null}
          </div>
        </AnchoredPanel>
      ) : null}
    </section>
  );
}
