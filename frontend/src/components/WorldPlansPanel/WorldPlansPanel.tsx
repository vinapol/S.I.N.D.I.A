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

function statutLabel(statut: string): string {
  if (statut === "running") return "en cours";
  if (statut === "pending") return "à valider";
  return statut;
}

export function WorldPlansPanel({ onOpenPanel }: Props) {
  const [plans, setPlans] = useState<WorldPlan[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [lastResult, setLastResult] = useState("");

  async function refresh() {
    try {
      const res = await listWorldPlans(undefined, "active");
      if (res.ok && res.data) setPlans(res.data);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "plans indisponibles");
    }
  }

  useEffect(() => {
    void refresh();
    const t = setInterval(() => void refresh(), 4000);
    return () => clearInterval(t);
  }, []);

  async function onDecide(id: string, accept: boolean, reason?: string) {
    setBusyId(id);
    setLastResult(accept ? "Exécution en cours…" : "");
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
        const exec = (
          res.data as
            | {
                execution?: {
                  hint?: string;
                  actions?: Array<{ type?: string; panel?: string }>;
                };
              }
            | undefined
        )?.execution;
        const hint = exec?.hint || res.hint || "Plan accepté et exécuté.";
        setLastResult(hint);
        const panel = exec?.actions?.find((a) => a.type === "open_panel")?.panel;
        if (panel && onOpenPanel) onOpenPanel(panel);
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="wp-panel">
      {error ? <p className="wp-error">{error}</p> : null}
      {lastResult ? <p className="wp-result">{lastResult}</p> : null}
      <p className="wp-hint">
        Résumé des plans actifs. Accepter lance les actions (sites, souvenirs,
        agenda…).
      </p>
      {plans.length === 0 ? (
        <p className="wp-empty">
          Aucun plan actif. Au chat : « trie mes mails » ou « prépare un plan
          pour… ».
        </p>
      ) : (
        <ul className="wp-list">
          {plans.map((p) => {
            const running = p.statut === "running" || busyId === p.id;
            const goal = (p.goal || "").replace(/^:\s*/, "").trim();
            const stepLabels = (p.steps || [])
              .map((s) => s.label || s.kind)
              .filter(Boolean);
            return (
              <li
                key={p.id}
                className={`wp-item${running ? " is-running" : ""}`}
              >
                <div className="wp-head">
                  <span className="wp-scenario">{p.scenario}</span>
                  <span
                    className={`wp-statut${
                      running ? " is-running" : ""
                    }`}
                  >
                    {running ? (
                      <span className="wp-pulse" aria-hidden="true" />
                    ) : null}
                    {statutLabel(running ? "running" : p.statut)}
                  </span>
                </div>
                <p className="wp-goal-summary">{goal || "(sans objectif)"}</p>
                {stepLabels.length > 0 ? (
                  <>
                    <p className="wp-steps-summary">
                      {stepLabels.length} étape
                      {stepLabels.length > 1 ? "s" : ""}
                    </p>
                    <ol className="wp-steps">
                      {stepLabels.map((label, i) => (
                        <li key={`${p.id}-${i}`}>{label}</li>
                      ))}
                    </ol>
                  </>
                ) : null}
                {running ? (
                  <p className="wp-running">Exécution en cours…</p>
                ) : p.statut === "pending" ? (
                  <div className="wp-actions">
                    <button
                      type="button"
                      className="wp-btn ok"
                      disabled={busyId !== null}
                      onClick={() => void onDecide(p.id, true)}
                    >
                      Accepter
                    </button>
                    <button
                      type="button"
                      className="wp-btn"
                      disabled={busyId !== null}
                      onClick={() => void onDecide(p.id, false)}
                    >
                      Rejeter
                    </button>
                    <button
                      type="button"
                      className="wp-btn"
                      disabled={busyId !== null}
                      title="Refuse comme irréaliste → candidate lexique HITL"
                      onClick={() => void onDecide(p.id, false, "irréaliste")}
                    >
                      Irréaliste
                    </button>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
