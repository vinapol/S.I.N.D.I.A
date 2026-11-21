import { useCallback, useEffect, useState } from "react";
import { decideAction, getPendingActions, type CausalAction } from "../../api/causalite";
import { formatDateFr } from "../../lib/dates";
import "./ActionQueue.css";

/** Résumé court des args d'une action en attente. */
function argsResume(args: Record<string, unknown>): string {
  const parts = Object.entries(args)
    .filter(([, v]) => v !== null && v !== undefined && `${v}`.trim() !== "")
    .map(([k, v]) => `${k}=${typeof v === "string" ? v.slice(0, 40) : String(v)}`);
  return parts.length > 0 ? parts.join(" · ") : "aucun argument";
}

/** File d'actions à effet sortant déclenchées par les règles causales :
 * rien ne part sans une validation explicite ici. */
export function ActionQueue() {
  const [actions, setActions] = useState<CausalAction[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const a = await getPendingActions();
      setActions(a);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
      setActions(null);
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 5000);
    return () => clearInterval(id);
  }, [refresh]);

  async function onDecide(actionId: string, approuve: boolean) {
    setBusy(true);
    try {
      await decideAction(actionId, approuve);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  if (actions === null && !error) {
    return <p className="aq-loading">file d'actions…</p>;
  }
  if (actions !== null && actions.length === 0) {
    return <p className="aq-empty">aucune action en attente</p>;
  }
  return (
    <div className="aq-body">
      {error ? <p className="aq-error">{error}</p> : null}
      <ul className="aq-list">
        {(actions ?? []).map((a) => (
          <li key={a.id} className="aq-action">
            <div className="aq-action-main">
              <span className="aq-tool">{a.tool_name}</span>
              <span className="aq-args">{argsResume(a.args)}</span>
              <span className="aq-when">{formatDateFr(a.created_at)}</span>
            </div>
            <div className="aq-action-btns">
              <button
                type="button"
                className="aq-btn aq-btn-ok"
                disabled={busy}
                onClick={() => onDecide(a.id, true)}
              >
                confirmer
              </button>
              <button
                type="button"
                className="aq-btn aq-btn-no"
                disabled={busy}
                onClick={() => onDecide(a.id, false)}
              >
                rejeter
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
