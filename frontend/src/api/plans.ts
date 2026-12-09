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
  /** pending | running | accepted | rejected | executed | active (= pending+running) */
  statut = "pending",
): Promise<{ ok: boolean; data?: WorldPlan[]; error?: string }> {
  const res = await fetch(
    `/world/plans?user_id=${encodeURIComponent(userId)}&statut=${encodeURIComponent(statut)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function getWorldPlan(
  id: string,
  userId = DEFAULT_USER_ID,
): Promise<{
  ok: boolean;
  data?: WorldPlan & { simulation?: { execution?: { hint?: string; ok?: boolean } } };
  error?: string;
}> {
  const res = await fetch(
    `/world/plans/${encodeURIComponent(id)}?user_id=${encodeURIComponent(userId)}`,
    { credentials: "include" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function decideWorldPlan(
  id: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
  reason?: string,
): Promise<{
  ok: boolean;
  error?: string;
  hint?: string;
  data?: WorldPlan & { execution?: unknown };
  lexicon_hitl?: unknown;
}> {
  const action = accept ? "accept" : "reject";
  const res = await fetch(
    `/world/plans/${encodeURIComponent(id)}/${action}?user_id=${encodeURIComponent(userId)}`,
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: accept ? undefined : JSON.stringify({ reason: reason || null }),
    },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
