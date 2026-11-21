// Phase 4 — Causalité : journal (règles/predictions/actions) et file d'actions.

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

export type CausalJournal = {
  regles: CausalRegle[];
  predictions: CausalPrediction[];
  actions: CausalAction[];
};

export async function getCausalJournal(userId = "moise"): Promise<CausalJournal> {
  const res = await fetch(`/causality?user_id=${encodeURIComponent(userId)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error("journal causal indisponible");
  return data.data as CausalJournal;
}

export async function getPendingActions(userId = "moise"): Promise<CausalAction[]> {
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
  userId = "moise",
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
