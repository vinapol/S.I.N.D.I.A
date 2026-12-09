import { useEffect, useState } from "react";
import { decideWorldPlan, getWorldPlan } from "../../api/plans";
import "./HitlPlanCard.css";

export type HitlPlanPayload = {
  plan_id: string;
  goal?: string;
  scenario?: string;
  steps?: Array<{ kind?: string; label?: string }>;
  statut?: string;
};

type Props = {
  payload: HitlPlanPayload;
  onDone?: (statut: string) => void;
};

export function parseHitlPlanPayload(body: string): HitlPlanPayload | null {
  try {
    const data = JSON.parse(body) as HitlPlanPayload;
    if (!data?.plan_id) return null;
    return data;
  } catch {
    return null;
  }
}

export function HitlPlanCard({ payload, onDone }: Props) {
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<"idle" | "running" | "done">("idle");
  const [status, setStatus] = useState("");
  const [finalStatut, setFinalStatut] = useState(payload.statut || "pending");

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    async function refresh() {
      if (!payload.plan_id) return;
      try {
        const res = await getWorldPlan(payload.plan_id);
        if (cancelled || !res.ok || !res.data) return;
        const st = res.data.statut || "pending";
        const hint =
          res.data.simulation?.execution?.hint ||
          (st === "executed"
            ? "Plan exécuté."
            : st === "running"
              ? "Exécution en cours…"
              : "");
        setFinalStatut(st);
        if (st === "running") {
          setPhase("running");
          setStatus(hint);
          timer = window.setTimeout(() => void refresh(), 2500);
        } else if (st === "executed" || st === "rejected") {
          setPhase("done");
          setStatus(hint);
        } else if (st === "accepted") {
          // accepté mais exec incomplète → bouton Accepter reste pour relancer
          setPhase("idle");
          setStatus(hint || "Exécution incomplète — tu peux relancer.");
        } else {
          setPhase("idle");
        }
      } catch {
        /* ignore */
      }
    }

    void refresh();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [payload.plan_id]);

  async function decide(accept: boolean, reason?: string) {
    if (!payload.plan_id || busy) return;
    setBusy(true);
    setStatus("");
    if (accept) {
      setPhase("running");
      setStatus("Exécution en cours…");
    }
    try {
      const res = await decideWorldPlan(payload.plan_id, accept, undefined, reason);
      if (!accept) {
        setFinalStatut("rejected");
        setStatus(
          reason === "irréaliste"
            ? "Plan rejeté comme irréaliste."
            : "Plan rejeté.",
        );
        setPhase("done");
        onDone?.("rejected");
      } else if (!res.ok) {
        // déjà executed → afficher terminé
        const err = res.error || res.hint || "Échec d’exécution";
        if (/déjà tranché \(executed\)/i.test(err)) {
          setFinalStatut("executed");
          setStatus("Plan déjà terminé.");
          setPhase("done");
        } else {
          setPhase("idle");
          setStatus(err);
        }
      } else {
        const st =
          (res.data as { statut?: string } | undefined)?.statut || "executed";
        const exec = (res.data as { execution?: { hint?: string } } | undefined)
          ?.execution;
        setFinalStatut(st);
        setStatus(exec?.hint || res.hint || "Plan exécuté.");
        setPhase(st === "running" ? "running" : "done");
        onDone?.(st);
      }
    } catch (e) {
      setPhase("idle");
      setStatus(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  const steps = payload.steps || [];
  const running = phase === "running" || finalStatut === "running";
  const canDecide = phase !== "done" && !running;

  return (
    <div
      className={`hitl-plan-card${phase === "done" ? " is-done" : ""}${
        running ? " is-running" : ""
      }`}
    >
      <header className="hitl-plan-head">
        <span className="hitl-plan-badge">
          {running
            ? "Plan en cours"
            : phase === "done"
              ? finalStatut === "rejected"
                ? "Plan rejeté"
                : "Plan terminé"
              : finalStatut === "accepted"
                ? "À relancer"
                : "Plan à valider"}
        </span>
        <h3 className="hitl-plan-title">{payload.goal || "Objectif"}</h3>
        <p className="hitl-plan-meta">
          {payload.scenario || "organisation"}
          {steps.length ? ` · ${steps.length} étape${steps.length > 1 ? "s" : ""}` : ""}
        </p>
      </header>
      {steps.length > 0 ? (
        <ol className="hitl-plan-steps">
          {steps.map((s, i) => (
            <li key={`${payload.plan_id}-${i}`} className="hitl-plan-step">
              <span className="hitl-plan-step-idx" aria-hidden="true">
                {i + 1}
              </span>
              <span className="hitl-plan-step-body">
                <span className="hitl-plan-step-label">
                  {s.label || s.kind || "étape"}
                </span>
                {s.kind && s.label && s.kind !== s.label ? (
                  <span className="hitl-plan-step-kind">{s.kind}</span>
                ) : null}
              </span>
            </li>
          ))}
        </ol>
      ) : null}
      {running ? (
        <p className="hitl-plan-running" role="status">
          <span className="hitl-plan-pulse" aria-hidden="true" />
          Exécution en cours…
        </p>
      ) : null}
      {status && !running ? <p className="hitl-plan-status">{status}</p> : null}
      {canDecide ? (
        <div className="hitl-plan-actions">
          <button
            type="button"
            className="hitl-plan-btn hitl-plan-btn--ok"
            disabled={busy}
            onClick={() => void decide(true)}
          >
            {finalStatut === "accepted" ? "Relancer" : "Accepter"}
          </button>
          {finalStatut === "pending" ? (
            <>
              <button
                type="button"
                className="hitl-plan-btn hitl-plan-btn--no"
                disabled={busy}
                onClick={() => void decide(false)}
              >
                Rejeter
              </button>
              <button
                type="button"
                className="hitl-plan-btn"
                disabled={busy}
                title="Refuse comme irréaliste"
                onClick={() => void decide(false, "irréaliste")}
              >
                Irréaliste
              </button>
            </>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
