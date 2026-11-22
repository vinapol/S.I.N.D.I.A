// Client API SINDIA — un seul endroit pour l'adresse du backend.
//
// EXPO_PUBLIC_API_BASE est lu depuis mobile/.env par Expo (préfixe EXPO_PUBLIC_ :
// seule façon d'exposer une variable au bundle).
//   - Téléphone réel sur le même Wi-Fi : http://<IP-LAN-du-PC>:8000
//     (adresse affichée par `make backend`)
//   - Émulateur Android : http://10.0.2.2:8000 (alias de localhost du PC)
//   - App née en React Native : le CORS ne s'applique pas (fetch natif) ;
//     seule expo web en est sujet.

export const API_BASE = process.env.EXPO_PUBLIC_API_BASE ?? "http://10.0.2.2:8000";

export const DEFAULT_USER_ID = "moise";

export type ChatReply = {
  ok: boolean;
  intent: string;
  session_id: string;
  audio_url: string | null;
  result: { reply?: string; message?: string; [k: string]: unknown };
};

function err(res: Response, fallback: string): Error {
  return new Error(`${fallback} (HTTP ${res.status})`);
}

/** GET /health — true si l'API répond. */
export async function ping(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/health`);
    return res.ok;
  } catch {
    return false;
  }
}

/** POST /chat — question → réponse SINDIA (timeout long : LLM local sur CPU). */
export async function chat(
  message: string,
  opts: { user_id?: string; session_id?: string; voice?: boolean } = {},
): Promise<ChatReply> {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message,
      user_id: opts.user_id ?? DEFAULT_USER_ID,
      session_id: opts.session_id ?? "default",
      voice: opts.voice ?? false,
    }),
  });
  if (!res.ok) throw err(res, "échec du chat");
  return res.json();
}

/** URL absolue d'un chemin relatif renvoyé par l'API (/tts/audio/…, /documents/…/file). */
export function absoluteUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_BASE}${path.startsWith("/") ? "" : "/"}${path}`;
}

// ---------------------------------------------------------------- Phase 3 : perception

export type PerceptionMesure = {
  id: number;
  capteur: string;
  metrique: string;
  valeur: number;
  unite: string;
  anomalie: boolean;
  mesure_at: string;
};

export type PerceptionJob = {
  id: string;
  capteur: string;
  intervalle_s: number;
  active: boolean;
  seuils: Record<string, number>;
  dernier_run: string | null;
};

export type PerceptionJournal = {
  mesures: PerceptionMesure[];
  jobs: PerceptionJob[];
};

/** GET /perception — journal « activité récente » (mesures + jobs). */
export async function getPerceptionJournal(
  opts: { user_id?: string; limit?: number } = {},
): Promise<PerceptionJournal> {
  const q = `user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}&limit=${opts.limit ?? 50}`;
  const res = await fetch(`${API_BASE}/perception?${q}`);
  if (!res.ok) throw err(res, "journal indisponible");
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "journal indisponible");
  return data.data as PerceptionJournal;
}

/** POST /perception/run — déclenchement manuel des jobs arrivés à échéance. */
export async function runPerceptionNow(opts: { user_id?: string } = {}) {
  const res = await fetch(`${API_BASE}/perception/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: opts.user_id ?? DEFAULT_USER_ID }),
  });
  if (!res.ok) throw err(res, "échec du relevé");
  return res.json();
}

type SystemSnapshotReply = {
  ok: boolean;
  cpu_pct: number;
  ram_pct: number;
  ram_used_gib: number;
  ram_total_gib: number;
  swap_pct: number;
  disk_pct: number;
  disk_used_gib: number;
  disk_total_gib: number;
  load5: number;
  uptime_h: number;
  [k: string]: unknown;
};

/** GET /system — instantané CPU / RAM / disque de la machine backend. */
export async function getSystem(): Promise<SystemSnapshotReply> {
  const res = await fetch(`${API_BASE}/system`);
  if (!res.ok) throw err(res, "mesures indisponibles");
  const data = await res.json();
  if (!data?.ok) throw new Error("mesures indisponibles");
  return data as SystemSnapshotReply;
}

/** POST /perception — crée/met à jour le job du capteur machine. */
export async function upsertMachineJob(
  intervalle_s: number,
  seuils: Record<string, number>,
  opts: { user_id?: string } = {},
) {
  const res = await fetch(`${API_BASE}/perception`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: opts.user_id ?? DEFAULT_USER_ID,
      capteur: "machine",
      intervalle_s,
      seuils,
      active: true,
    }),
  });
  if (!res.ok) throw err(res, "échec de l'enregistrement du job");
  return res.json();
}

/** DELETE /perception/{job_id} — supprime un job capteur. */
export async function deletePerceptionJob(
  jobId: string,
  opts: { user_id?: string } = {},
) {
  const q = `user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}`;
  const res = await fetch(`${API_BASE}/perception/${encodeURIComponent(jobId)}?${q}`, {
    method: "DELETE",
  });
  if (!res.ok) throw err(res, "échec de la suppression du job");
  return res.json();
}

// ---------------------------------------------------------------- Phases 1/2/2bis : mémoire

export type Fact = {
  id: string;
  content: string;
  tags: string[];
  created_at?: string;
  updated_at?: string;
  conflit?: boolean;
  source?: string | null;
  confiance?: number | null;
  valid_from?: string | null;
  valid_until?: string | null;
};

export type RelationCandidate = {
  id: string;
  kind: "subset" | "instance" | "pair";
  gauche: string;
  rel: string;
  droite: string;
  statut: "pending" | "accepted" | "rejected";
  fact_id: string | null;
  source: string;
  created_at?: string;
  decided_at?: string | null;
};

/** GET /memory/facts — faits vivants (ou historique / conflits). */
export async function listMemoryFacts(
  opts: { user_id?: string; conflit?: boolean; include_expired?: boolean } = {},
): Promise<Fact[]> {
  const q = new URLSearchParams({ user_id: opts.user_id ?? DEFAULT_USER_ID });
  if (opts.conflit !== undefined) q.set("conflit", String(opts.conflit));
  if (opts.include_expired) q.set("include_expired", "1");
  const res = await fetch(`${API_BASE}/memory/facts?${q.toString()}`);
  if (!res.ok) throw err(res, "faits indisponibles");
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "faits indisponibles");
  return data.data as Fact[];
}

/** POST /memory/facts — crée un fait daté (défaut valid_from=now). */
export async function createMemoryFact(
  content: string,
  opts: { tags?: string[]; user_id?: string; source?: string } = {},
) {
  const res = await fetch(`${API_BASE}/memory/facts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      content,
      tags: opts.tags ?? ["mobile"],
      user_id: opts.user_id ?? DEFAULT_USER_ID,
      source: opts.source ?? "user",
    }),
  });
  if (!res.ok) throw err(res, "échec de la création du fait");
  return res.json();
}

/** POST /memory/facts/resolve — tranche un conflit : le fait donné gagne. */
export async function resolveFact(
  factId: string,
  opts: { user_id?: string } = {},
) {
  const res = await fetch(`${API_BASE}/memory/facts/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: opts.user_id ?? DEFAULT_USER_ID, fact_id: factId }),
  });
  if (!res.ok) throw err(res, "échec de la résolution");
  return res.json();
}

type CandidatesReply = { ok: boolean; data?: RelationCandidate[]; error?: string };

/** GET /memory/candidates — file de validation des relations proposées. */
export async function listRelationCandidates(
  statut: RelationCandidate["statut"] = "pending",
  opts: { user_id?: string } = {},
): Promise<RelationCandidate[]> {
  const q = `user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}&statut=${statut}`;
  const res = await fetch(`${API_BASE}/memory/candidates?${q}`);
  if (!res.ok) throw err(res, "candidates indisponibles");
  const data = (await res.json()) as CandidatesReply;
  if (!data?.ok) throw new Error(data?.error ?? "candidates indisponibles");
  return data.data ?? [];
}

/** POST /memory/candidates/{id}/accept|reject — valide ou rejette une candidate. */
export async function decideRelationCandidate(
  candidateId: string,
  accept: boolean,
  opts: { user_id?: string } = {},
) {
  const action = accept ? "accept" : "reject";
  const res = await fetch(
    `${API_BASE}/memory/candidates/${encodeURIComponent(candidateId)}/${action}`
      + `?user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}`,
    { method: "POST" },
  );
  if (!res.ok) throw err(res, "échec de la décision");
  return res.json();
}

// ---------------------------------------------------------------- Phase 4 : causalité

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

/** GET /causality — journal : règles (confiance), prédictions, actions récentes. */
export async function getCausalJournal(
  opts: { user_id?: string } = {},
): Promise<CausalJournal> {
  const q = `user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}`;
  const res = await fetch(`${API_BASE}/causality?${q}`);
  if (!res.ok) throw err(res, "journal causal indisponible");
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "journal causal indisponible");
  return data.data as CausalJournal;
}

/** GET /causality/actions — actions à effet sortant en attente de validation. */
export async function getPendingActions(
  opts: { user_id?: string } = {},
): Promise<CausalAction[]> {
  const q = `user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}`;
  const res = await fetch(`${API_BASE}/causality/actions?${q}`);
  if (!res.ok) throw err(res, "file d'actions indisponible");
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "file d'actions indisponible");
  return data.data as CausalAction[];
}

/** POST /causality/actions/{id}/confirm|reject — tranche une action en file. */
export async function decideAction(
  actionId: string,
  approuve: boolean,
  opts: { user_id?: string } = {},
) {
  const action = approuve ? "confirm" : "reject";
  const res = await fetch(
    `${API_BASE}/causality/actions/${encodeURIComponent(actionId)}/${action}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: opts.user_id ?? DEFAULT_USER_ID, approuve }),
    },
  );
  if (!res.ok) throw err(res, "échec de la décision");
  return res.json();
}
