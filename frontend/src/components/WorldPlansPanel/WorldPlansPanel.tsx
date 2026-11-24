import { useEffect, useState } from "react";
import {
  decideWorldPlan,
  listWorldPlans,
  type WorldPlan,
} from "../../api/plans";
import "./WorldPlansPanel.css";

export function WorldPlansPanel() {
  const [plans, setPlans] = useState<WorldPlan[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function refresh() {
    try {
      const res = await listWorldPlans();
      if (res.ok && res.data) setPlans(res.data);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "plans indisponibles");
    }
  }

  useEffect(() => {
    void refresh();
    const t = setInterval(() => void refresh(), 10000);
    return () => clearInterval(t);
  }, []);

  async function onDecide(id: string, accept: boolean) {
    setBusy(true);
    try {
      await decideWorldPlan(id, accept);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="wp-panel">
      {error ? <p className="wp-error">{error}</p> : null}
      <p className="wp-hint">
        Plans courts (1–2 pas) issus du simulateur / errance. Rien ne s&apos;exécute
        sans acceptation.
      </p>
      {plans.length === 0 ? (
        <p className="wp-empty">
          Aucun plan en attente. Au chat : « prépare un plan pour stabiliser le
          cpu ».
        </p>
      ) : (
        <ul className="wp-list">
          {plans.map((p) => (
            <li key={p.id} className="wp-item">
              <div className="wp-head">
                <span className="wp-scenario">{p.scenario}</span>
                <span className="wp-goal">{p.goal}</span>
              </div>
              <ol className="wp-steps">
                {(p.steps || []).map((s, i) => (
                  <li key={`${p.id}-${i}`}>{s.label || s.kind}</li>
                ))}
              </ol>
              <div className="wp-actions">
                <button
                  type="button"
                  className="wp-btn ok"
                  disabled={busy}
                  onClick={() => void onDecide(p.id, true)}
                >
                  Accepter
                </button>
                <button
                  type="button"
                  className="wp-btn"
                  disabled={busy}
                  onClick={() => void onDecide(p.id, false)}
                >
                  Rejeter
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
