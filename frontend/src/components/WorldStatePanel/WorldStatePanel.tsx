import { useEffect, useState } from "react";
import {
  getWorldState,
  WORLD_PANEL_SLOT_IDS,
  type WorldState,
} from "../../api/world";
import "./WorldStatePanel.css";

function fmtSlot(value: number | null | undefined, unit?: string): string {
  if (value === null || value === undefined) return "—";
  const u = unit || "";
  if (u === "bool") return value >= 0.5 ? "oui" : "non";
  if (Number.isInteger(value)) return `${value}${u ? ` ${u}` : ""}`;
  return `${Number(value).toFixed(1)}${u ? ` ${u}` : ""}`;
}

function shortLabel(id: string): string {
  const tail = id.includes(".") ? id.split(".").slice(1).join(".") : id;
  return tail.replace(/_/g, " ");
}

export function WorldStatePanel() {
  const [st, setSt] = useState<WorldState | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    async function load() {
      try {
        const w = await getWorldState();
        if (live) {
          setSt(w);
          setError("");
        }
      } catch (e) {
        if (live) setError(e instanceof Error ? e.message : "indisponible");
      }
    }
    void load();
    const t = setInterval(() => void load(), 15000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, []);

  if (error) return <p className="ws-error">{error}</p>;
  if (!st) return <p className="ws-muted">Chargement état monde…</p>;

  const anom = st.machine?.anomalies?.length ?? 0;
  const rules = st.machine?.causal?.active_rules ?? 0;
  const snippets = st.code?.snippets_passed?.length ?? 0;
  const prov = st.memoire?.par_provenance || {};
  const g = st.graphe || {};
  const digital = st.state;
  const keySlots = digital
    ? WORLD_PANEL_SLOT_IDS.map((id) => digital.slots?.[id]).filter(Boolean)
    : [];

  return (
    <div className="ws-panel">
      <div className="ws-grid">
        <div className="ws-card">
          <span className="ws-label">Machine</span>
          <span className="ws-val">
            {anom} anom. · {rules} règles
          </span>
        </div>
        <div className="ws-card">
          <span className="ws-label">Code</span>
          <span className="ws-val">
            {snippets} snippets · web {st.code?.exploration?.web?.pending ?? 0}
          </span>
        </div>
        <div className="ws-card">
          <span className="ws-label">Graphe</span>
          <span className="ws-val">
            ⊆{g.subsets ?? 0} ∈{g.instances ?? 0} R{g.pairs ?? 0}
          </span>
        </div>
      </div>
      {digital ? (
        <div className="ws-digital">
          <p className="ws-prov">
            DigitalState v{digital.schema_version} ·{" "}
            {digital.summary?.n_observed ?? 0}/{digital.summary?.n_slots ?? 0}{" "}
            observés
            {digital.summary?.n_anomalies
              ? ` · ${digital.summary.n_anomalies} anom.`
              : ""}
          </p>
          <ul className="ws-slots">
            {keySlots.map((s) => (
              <li
                key={s!.id}
                className={s!.anomalie ? "hot" : undefined}
                title={s!.source || s!.id}
              >
                <span className="ws-slot-id">{shortLabel(s!.id)}</span>
                <span className="ws-slot-val">
                  {fmtSlot(s!.value, s!.unit)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <>
          {Object.keys(prov).length > 0 ? (
            <p className="ws-prov">
              Provenances récentes :{" "}
              {Object.entries(prov)
                .map(([k, n]) => `${k}×${n}`)
                .join(" · ")}
            </p>
          ) : null}
          {(st.machine?.mesures || []).slice(0, 4).length > 0 ? (
            <ul className="ws-mesures">
              {(st.machine?.mesures || []).slice(0, 4).map((m) => (
                <li key={m.metrique} className={m.anomalie ? "hot" : undefined}>
                  {m.metrique}={m.valeur}
                  {m.unite ? ` ${m.unite}` : ""}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      )}
    </div>
  );
}
