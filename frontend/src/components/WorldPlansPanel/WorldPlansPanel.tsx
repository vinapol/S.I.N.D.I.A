import { useEffect, useState } from "react";
import {
  decideWorldPlan,
  listWorldPlans,
  type WorldPlan,
} from "../../api/plans";
import "./WorldPlansPanel.css";

type Props = {
  /** Navigation UI après accept (ex. suivi_tri, suivi_codeur, relation_validate). */
  onOpenPanel?: (panel: string) => void;
};

export function WorldPlansPanel({ onOpenPanel }: Props) {
  const [plans, setPlans] = useState<WorldPlan[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [lastResult, setLastResult] = useState("");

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

  async function onDecide(id: string, accept: boolean, reason?: string) {
    setBusy(true);
    setLastResult("");
    try {
      const res = await decideWorldPlan(id, accept, undefined, reason);
      if (!accept) {
        setLastResult(
          reason === "irréaliste"
            ? "Plan rejeté comme irréaliste (candidate lexique si créée)."
            : "Plan rejeté.",
        );
      } else if (!res.ok) {
        setError(res.error || res.hint || "exécution partielle / échouée");
        setLastResult(res.hint || res.error || "");
      } else {
        const exec = (res.data as { execution?: { hint?: string; actions?: Array<{ type?: string; panel?: string }> } } | undefined)
          ?.execution;
        const hint = exec?.hint || res.hint || "Plan accepté et exécuté.";
        setLastResult(hint);
        const panel = exec?.actions?.find((a) => a.type === "open_panel")?.panel;
        if (panel && onOpenPanel) onOpenPanel(panel);
      }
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
      {lastResult ? <p className="wp-result">{lastResult}</p> : null}
      <p className="wp-hint">
        Checklist du jour (HITL). Accepter lance les actions possibles
        (agenda, triage, Codeur…) — le reste reste à valider dans Suivi.
      </p>
      {plans.length === 0 ? (
        <p className="wp-empty">
          Aucun plan en attente. Au chat : « trie mes mails » ou « prépare un
          plan pour… ».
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
                <button
                  type="button"
                  className="wp-btn"
                  disabled={busy}
                  title="Refuse comme irréaliste → candidate lexique HITL"
                  onClick={() => void onDecide(p.id, false, "irréaliste")}
                >
                  Irréaliste
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
