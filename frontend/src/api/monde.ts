import { DEFAULT_USER_ID } from "../lib/identity";

export type MondeAtom = {
  domain: string;
  pred: string;
  args: string[];
  value?: string | null;
  cmp?: string | null;
  high?: string | null;
};

export type MondePredictedAtom = MondeAtom & {
  conf?: number;
  kind?: "direct" | "derived";
  expires_at?: number;
  p_persist?: number;
  drift?: {
    expected?: number | string | null;
    sigma?: number | null;
    mean_rate?: number | null;
  };
};

export type MondeExpectedPassive = {
  domain: string;
  pred: string;
  args: string[];
  current?: string | number | null;
  expected?: string | number | null;
  sigma?: number | null;
  p_change?: number | null;
  p_expired?: number | null;
  basis?: string;
};

export type MondePassiveChange = {
  domain: string;
  pred: string;
  args: string[];
  before?: string | number | null;
  after?: string | number | null;
  kind?: "drift" | "transition" | "ttl" | "observation_only" | string;
  p?: number | null;
};

export type MondeActionStats = {
  n_model?: number;
  k_confirmed?: number;
  k_partial?: number;
  k_contradicted?: number;
  model_mean?: number;
  n_exec?: number;
  k_run_failed?: number;
  n_decided?: number;
  k_rejected?: number;
  mean_surprise?: number | null;
};

export type MondePrediction = {
  version?: number;
  action?: string;
  made_at?: string;
  horizon_s?: number;
  basis?: string;
  prior?: number;
  p_success?: number;
  real?: boolean;
  model_conf?: number;
  stats?: MondeActionStats | null;
  expected_add?: MondePredictedAtom[];
  expected_derived?: MondePredictedAtom[];
  expected_remove?: MondePredictedAtom[];
  expected_passive?: MondeExpectedPassive[];
  notes?: string[];
};

export type MondeComparison = {
  class?: "confirmed" | "partial" | "contradicted" | "unverifiable" | "run_failed";
  label?: string;
  surprise_bits?: number;
  n_confirmed?: number;
  n_contradicted?: number;
  n_missing?: number;
  n_unverifiable?: number;
  n_drift_explained?: number;
  side_effects?: boolean;
  side_effects_checked?: boolean;
  side_effect_atoms?: Array<MondeAtom & { change?: "added" | "removed" }>;
  passive_changes?: MondePassiveChange[];
  n_passive?: number;
  p_success?: number | null;
  basis?: string | null;
  predicted?: boolean;
};

export type MondeThresholdDetail = {
  action?: string;
  tunable_key?: string;
  slot?: string;
  cmp?: string;
  old?: number | null;
  new?: number | null;
  n_ok_side?: number | null;
  k_ok_side?: number | null;
  n_other?: number | null;
  k_other?: number | null;
  n_trials?: number | null;
  unit_fr?: string;
};

export type MondeProposal = {
  id: string;
  user_id: string;
  statut: string;
  name: string;
  preconditions: MondeAtom[];
  add: MondeAtom[];
  delete: MondeAtom[];
  summary: string;
  created_at: string;
  prediction?: MondePrediction | null;
  execution?: {
    real?: boolean;
    model_only?: boolean;
    steps?: string[];
    reversible?: boolean;
    threshold?: MondeThresholdDetail;
    payload?: MondeThresholdDetail & {
      tunable?: string;
    };
  };
  outcome?: {
    status?: string;
    real?: boolean;
    notes?: string[];
    event_id?: string;
    sources?: Array<{ url?: string; domain?: string; title?: string }>;
    checks?: Array<{
      slot: string;
      expected?: string | null;
      observed?: string | null;
      cmp?: string;
      ok?: boolean | null;
      effect?: "add" | "delete";
      verdict?:
        | "confirmed"
        | "contradicted"
        | "missing"
        | "unverifiable"
        | "drift_explained";
      explained_by?: { kind?: string; p?: number | null };
    }>;
    comparison?: MondeComparison;
  } | null;
};

export type MondeActionModel = {
  name: string;
  executor: string;
  prior: number;
  horizon_s: number;
  tunables: Array<{
    key: string;
    slot: string;
    slot_fr?: string;
    cmp: string;
    cmp_symbol?: string;
    default: number | null;
    min_value: number;
    max_value: number;
    unit_fr: string;
    active?: { value: number; since: number; source_proposal_id?: string | null } | null;
    rejected?: { value: number; since: number } | null;
    trials?: { n_trials?: number; k_ok?: number; raw?: number };
  }>;
};

export async function listMondeProposals(
  userId = DEFAULT_USER_ID,
): Promise<MondeProposal[]> {
  const res = await fetch(
    `/world/monde/proposals?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  return Array.isArray(body.data) ? body.data : [];
}

export async function decideMondeProposal(
  id: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
): Promise<{ outcome?: MondeProposal["outcome"] }> {
  const verb = accept ? "accept" : "reject";
  const res = await fetch(
    `/world/monde/proposals/${encodeURIComponent(id)}/${verb}?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  if (body && body.ok === false) {
    throw new Error(body.error || "décision refusée");
  }
  return body;
}

export async function listMondeModels(
  userId = DEFAULT_USER_ID,
): Promise<MondeActionModel[]> {
  const res = await fetch(
    `/world/monde/models?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const body = await res.json();
  return Array.isArray(body.models) ? body.models : [];
}
