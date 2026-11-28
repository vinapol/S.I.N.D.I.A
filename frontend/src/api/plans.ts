import { DEFAULT_USER_ID } from "../lib/identity";
export type WorldPlan = {
  id: string;
  goal: string;
  scenario: string;
  steps: Array<{ kind?: string; label?: string; confiance?: number }>;
  statut: string;
  created_at?: string;
};

export async function listWorldPlans(
  userId = DEFAULT_USER_ID,
  statut = "pending",
): Promise<{ ok: boolean; data?: WorldPlan[]; error?: string }> {
  const res = await fetch(
    `/world/plans?user_id=${encodeURIComponent(userId)}&statut=${statut}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function decideWorldPlan(
  id: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
): Promise<{
  ok: boolean;
  error?: string;
  hint?: string;
  data?: WorldPlan & { execution?: unknown };
}> {
  const action = accept ? "accept" : "reject";
  const res = await fetch(
    `/world/plans/${encodeURIComponent(id)}/${action}?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
