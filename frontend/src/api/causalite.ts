import { DEFAULT_USER_ID } from "../lib/identity";
// Phase 4 — Causalité : journal (règles/predictions/actions) et file d'actions.
// Phase 7 — candidates causales apprises des mesures (file de validation).

export type CausalCandidate = {
  id: string;
  metrique_a: string;
  metrique_b: string;
  op: string;
  seuil_a: number;
  seuil_b: number;
  periodes: number;
  occurrences: number;
  occasions: number;
  taux: number;
  delai_moyen_s: number;
  fenetre_s: number;
  statut: "pending" | "accepted" | "rejected";
  rule_id: string | null;
  source: string;
  created_at: string;
  decided_at: string | null;
};

export type CausalRegle = {
  id: string;
  declencheur: string;
  metrique: string;
  op: string;
  seuil: number;
  periodes: number;
  action_kind: "evenement" | "tool" | "predire";
  evenement: string | null;
  tool_name: string | null;
  prediction: string | null;
  delai_s: number | null;
  confiance: number;
  active: boolean;
  dernier_declenchement: string | null;
  created_at: string;
};

export type CausalPrediction = {
  id: string;
  rule_id: string;
  contenu: string;
  echeance: string;
  verdict: "correcte" | "fausse" | "indeterminee" | null;
  verifie_at: string | null;
  created_at: string;
};

export type CausalAction = {
  id: string;
  tool_name: string;
  args: Record<string, unknown>;
  statut: "pending" | "executed" | "rejected" | "erreur";
  erreur: string | null;
  rule_id: string | null;
  created_at: string;
  decided_at: string | null;
};

export type CausalRegleStats = {
  rule_id: string;
  metrique: string;
  confiance: number;
  active: boolean;
  jugees: number;
  correctes: number;
  fausses: number;
  en_attente: number;
  taux_reussite: number | null;
};

export type CausalJournal = {
  regles: CausalRegle[];
  predictions: CausalPrediction[];
  actions: CausalAction[];
  stats_regles?: CausalRegleStats[];
  prediction_min_confiance?: number;
  causal_learn_active?: boolean;
};

export async function getCausalJournal(userId = DEFAULT_USER_ID): Promise<CausalJournal> {
  const res = await fetch(`/causality?user_id=${encodeURIComponent(userId)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error("journal causal indisponible");
  return data.data as CausalJournal;
}

export async function getPendingActions(userId = DEFAULT_USER_ID): Promise<CausalAction[]> {
  const res = await fetch(
    `/causality/actions?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error("file d'actions indisponible");
  return data.data as CausalAction[];
}

export async function decideAction(
  actionId: string,
  approuve: boolean,
  userId = DEFAULT_USER_ID,
) {
  const res = await fetch(
    `/causality/actions/${encodeURIComponent(actionId)}/${approuve ? "confirm" : "reject"}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, approuve }),
    },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export type Verification = {
  type: string;
  metrique: string;
  seuil: number;
};

export type RegleInput = {
  metrique: string;
  seuil: number;
  op: string;
  action_kind: "evenement" | "tool" | "predire";
  evenement?: string | null;
  tool_name?: string | null;
  prediction?: string | null;
  delai_s?: number | null;
  verification?: Verification | null;
  anti_spam_s?: number;
};

export async function createRegle(regle: RegleInput, userId = DEFAULT_USER_ID) {
  const res = await fetch("/causality", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, ...regle }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "création refusée");
  return data;
}

export async function supprimerRegle(regleId: string, userId = DEFAULT_USER_ID) {
  const res = await fetch(
    `/causality/${encodeURIComponent(regleId)}?user_id=${encodeURIComponent(userId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "suppression refusée");
  return data;
}

// ---------------------------------------------------------------- Phase 7

export async function getCausalCandidates(
  statut = "pending",
  userId = DEFAULT_USER_ID,
): Promise<CausalCandidate[]> {
  const res = await fetch(
    `/causality/candidates?statut=${encodeURIComponent(statut)}&user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error("candidates causales indisponibles");
  return data.data as CausalCandidate[];
}

export async function decideCausalCandidate(
  candidateId: string,
  accept: boolean,
  userId = DEFAULT_USER_ID,
) {
  const res = await fetch(
    `/causality/candidates/${encodeURIComponent(candidateId)}/${accept ? "accept" : "reject"}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId }),
    },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "décision refusée");
  return data;
}
