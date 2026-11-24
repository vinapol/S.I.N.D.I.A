import { useEffect, useState } from "react";
import { getWorldState, type WorldState } from "../../api/world";
import "./WorldStatePanel.css";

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
    </div>
  );
}
