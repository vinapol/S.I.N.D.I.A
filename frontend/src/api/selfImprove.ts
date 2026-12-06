import { DEFAULT_USER_ID } from "../lib/identity";

export type FaiblesseStatut =
  | "ouverte"
  | "etudiee"
  | "proposee"
  | "corrigee"
  | "verifiee";

export type Faiblesse = {
  id: string;
  user_id: string;
  module: string;
  symptom: string;
  evidence: unknown;
  frequency: number;
  impact: number;
  hypothesis?: string | null;
  confidence: number;
  statut: FaiblesseStatut;
  pr_number?: number | null;
  created_at?: string;
  updated_at?: string;
};

export type SelfStatus = {
  ok: boolean;
  enabled: boolean;
  critic_llm?: boolean;
  hitl_self_model?: boolean;
  weaknesses?: Record<string, number>;
  n_traces?: number;
};

export async function getSelfStatus(
  userId = DEFAULT_USER_ID,
): Promise<SelfStatus> {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/self/status?${q}`, { credentials: "include" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function listSelfWeaknesses(
  userId = DEFAULT_USER_ID,
  opts?: { statut?: FaiblesseStatut; limit?: number },
): Promise<{ ok: boolean; items: Faiblesse[] }> {
  const q = new URLSearchParams({ user_id: userId });
  if (opts?.statut) q.set("statut", opts.statut);
  if (opts?.limit != null) q.set("limit", String(opts.limit));
  const res = await fetch(`/self/weaknesses?${q}`, { credentials: "include" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
