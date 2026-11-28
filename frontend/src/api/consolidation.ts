import { DEFAULT_USER_ID } from "../lib/identity";
export type ConsolidationStatus = {
  ok: boolean;
  active: boolean;
  interval_s: number;
  user_id: string;
  last_run: string | null;
  totals: Record<string, number>;
  pending_proposals: number;
  history: Array<Record<string, unknown>>;
};

export type ConsolidationProposal = {
  id: string;
  kind: "dedup_retract" | "symbol_merge";
  fingerprint: string;
  payload: Record<string, unknown>;
  statut: string;
  source: string;
  created_at?: string;
};

async function jsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export async function getConsolidationStatus(): Promise<ConsolidationStatus> {
  const res = await fetch("/memory/consolidation");
  return jsonOrThrow(res);
}

export async function startConsolidation(
  userId = DEFAULT_USER_ID,
): Promise<ConsolidationStatus> {
  const res = await fetch("/memory/consolidation/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId }),
  });
  return jsonOrThrow(res);
}

export async function stopConsolidation(): Promise<ConsolidationStatus> {
  const res = await fetch("/memory/consolidation/stop", { method: "POST" });
  return jsonOrThrow(res);
}

export async function stepConsolidation(
  userId = DEFAULT_USER_ID,
): Promise<Record<string, unknown>> {
  const res = await fetch(
    `/memory/consolidation/step?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  return jsonOrThrow(res);
}

export async function listConsolidationProposals(
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; proposals: ConsolidationProposal[] }> {
  const res = await fetch(
    `/memory/consolidation/proposals?user_id=${encodeURIComponent(userId)}&statut=pending`,
  );
  return jsonOrThrow(res);
}

export async function acceptConsolidationProposal(
  id: string,
  userId = DEFAULT_USER_ID,
): Promise<Record<string, unknown>> {
  const res = await fetch(
    `/memory/consolidation/proposals/${encodeURIComponent(id)}/accept?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  return jsonOrThrow(res);
}

export async function rejectConsolidationProposal(
  id: string,
  userId = DEFAULT_USER_ID,
): Promise<Record<string, unknown>> {
  const res = await fetch(
    `/memory/consolidation/proposals/${encodeURIComponent(id)}/reject?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  return jsonOrThrow(res);
}
