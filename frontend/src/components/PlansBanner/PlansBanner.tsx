import { useCallback, useEffect, useState } from "react";
import { listWorldPlans, type WorldPlan } from "../../api/plans";
import "./PlansBanner.css";

type Props = {
  /** Ouvre Suivi → Planification. */
  onOpenPlansPanel?: () => void;
};

function primaryPlan(plans: WorldPlan[]): WorldPlan | null {
  if (!plans.length) return null;
  const running = plans.find((p) => p.statut === "running");
  if (running) return running;
  const pending = plans.find((p) => p.statut === "pending");
  return pending || plans[0];
}

function labelFor(plan: WorldPlan | null, count: number): string {
  if (!plan) return "Plan en cours";
  if (plan.statut === "running") return "Plan en cours";
  if (plan.statut === "pending") return "Plan à valider";
  if (count > 1) return `Plans · ${count}`;
  return "Plan en cours";
}

export function PlansBanner({ onOpenPlansPanel }: Props) {
  const [plans, setPlans] = useState<WorldPlan[]>([]);

  const refresh = useCallback(async () => {
    try {
      const res = await listWorldPlans(undefined, "active");
      if (res.ok && res.data) setPlans(res.data);
      else setPlans([]);
    } catch {
      /* ignore poll errors */
    }
  }, []);

  useEffect(() => {
    void refresh();
    const t = window.setInterval(() => void refresh(), 4000);
    return () => window.clearInterval(t);
  }, [refresh]);

  if (plans.length === 0) return null;

  const plan = primaryPlan(plans);
  const running = plan?.statut === "running";
  const title = labelFor(plan, plans.length);
  const summary = (plan?.goal || "").replace(/^:\s*/, "").trim();

  return (
    <button
      type="button"
      className={`plans-float${running ? " is-running" : ""}${
        plan?.statut === "pending" ? " is-pending" : ""
      }`}
      aria-label={`${title}. Ouvrir Planification.`}
      title={summary || title}
      onClick={() => onOpenPlansPanel?.()}
    >
      {running ? (
        <span className="plans-float-pulse" aria-hidden="true" />
      ) : (
        <span className="plans-float-dot" aria-hidden="true" />
      )}
      <span className="plans-float-body">
        <span className="plans-float-title">{title}</span>
        {summary ? (
          <span className="plans-float-summary">{summary}</span>
        ) : null}
      </span>
      {plans.length > 1 ? (
        <span className="plans-float-count">{plans.length}</span>
      ) : null}
    </button>
  );
}
