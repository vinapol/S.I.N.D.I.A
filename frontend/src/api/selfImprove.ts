import { DEFAULT_USER_ID } from "../lib/identity";

export type FaiblesseStatut =
  | "ouverte"
  | "etudiee"
  | "proposee"
  | "corrigee"
  | "verifiee"
  | "rejetee";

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
  scheduler?: boolean;
  scheduler_running?: boolean;
  interval_s?: number;
  critic_llm?: boolean;
  hitl_self_model?: boolean;
  weaknesses?: Record<string, number>;
  n_traces?: number;
  usage?: Record<string, number>;
  limits?: Record<string, number>;
};

export type SelfProposal = {
  id: string;
  user_id: string;
  cycle_id?: string | null;
  statut: "pending" | "accepted" | "rejected";
  content_hash: string;
  payload: Record<string, unknown>;
  summary?: string;
  decided_by?: string | null;
  decided_at?: string | null;
  created_at?: string;
};

export type SelfAuditEntry = {
  ts?: string;
  phase?: string;
  user_id?: string;
  cycle_id?: string | null;
  payload?: Record<string, unknown>;
};

async function readJson<T>(res: Response): Promise<T> {
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<T>;
}

export async function getSelfStatus(
  userId = DEFAULT_USER_ID,
): Promise<SelfStatus> {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/self/status?${q}`, { credentials: "include" });
  return readJson(res);
}

export async function listSelfWeaknesses(
  userId = DEFAULT_USER_ID,
  opts?: { statut?: FaiblesseStatut; limit?: number },
): Promise<{ ok: boolean; items: Faiblesse[] }> {
  const q = new URLSearchParams({ user_id: userId });
  if (opts?.statut) q.set("statut", opts.statut);
  if (opts?.limit != null) q.set("limit", String(opts.limit));
  const res = await fetch(`/self/weaknesses?${q}`, { credentials: "include" });
  return readJson(res);
}

export async function setSelfWeaknessStatut(
  id: string,
  statut: FaiblesseStatut,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; faiblesse?: Faiblesse; error?: string }> {
  const res = await fetch(`/self/weaknesses/${encodeURIComponent(id)}/statut`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, statut }),
  });
  return readJson(res);
}

export async function listSelfProposals(
  userId = DEFAULT_USER_ID,
  opts?: { statut?: SelfProposal["statut"]; limit?: number },
): Promise<{ ok: boolean; items: SelfProposal[] }> {
  const q = new URLSearchParams({ user_id: userId });
  if (opts?.statut) q.set("statut", opts.statut);
  if (opts?.limit != null) q.set("limit", String(opts.limit));
  const res = await fetch(`/self/proposals?${q}`, { credentials: "include" });
  return readJson(res);
}

export async function acceptSelfProposal(
  id: string,
  contentHash: string,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; proposal?: SelfProposal; error?: string }> {
  const res = await fetch(`/self/proposals/${encodeURIComponent(id)}/accept`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, content_hash: contentHash }),
  });
  return readJson(res);
}

export async function rejectSelfProposal(
  id: string,
  contentHash: string,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; proposal?: SelfProposal; error?: string }> {
  const res = await fetch(`/self/proposals/${encodeURIComponent(id)}/reject`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, content_hash: contentHash }),
  });
  return readJson(res);
}

export async function listSelfAudit(
  userId = DEFAULT_USER_ID,
  opts?: { phase?: string; limit?: number },
): Promise<{
  ok: boolean;
  items: SelfAuditEntry[];
  usage?: Record<string, number>;
  limits?: Record<string, number>;
}> {
  const q = new URLSearchParams({ user_id: userId });
  if (opts?.phase) q.set("phase", opts.phase);
  if (opts?.limit != null) q.set("limit", String(opts.limit));
  const res = await fetch(`/self/audit?${q}`, { credentials: "include" });
  return readJson(res);
}

export async function runSelfCycle(
  userId = DEFAULT_USER_ID,
  maxResearch = 1,
): Promise<{
  ok: boolean;
  ran?: boolean;
  error?: string;
  proposals?: unknown[];
}> {
  const res = await fetch("/self/cycle/run", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, max_research: maxResearch }),
  });
  return readJson(res);
}
