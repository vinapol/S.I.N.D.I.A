// Client API SINDIA — un seul endroit pour l'adresse du backend.
//
// EXPO_PUBLIC_API_BASE est lu depuis mobile/.env par Expo (préfixe EXPO_PUBLIC_ :
// seule façon d'exposer une variable au bundle).
//   - Téléphone réel sur le même Wi-Fi : http://<IP-LAN-du-PC>:8000
//     (adresse affichée par `make backend`)
//   - Émulateur Android : http://10.0.2.2:8000 (alias de localhost du PC)
//   - App née en React Native : le CORS ne s'applique pas (fetch natif).
//     Expo web (http://localhost:8081) en est sujet : BACKEND_CORS_DEV=1.

export const API_BASE = process.env.EXPO_PUBLIC_API_BASE ?? "http://10.0.2.2:8000";


export const DEFAULT_USER_ID =
  process.env.EXPO_PUBLIC_DEFAULT_USER_ID?.trim() || "default";

/** Auth mobile — Bearer (AUTH_ENABLED côté backend). */
const AUTH_USER = process.env.EXPO_PUBLIC_AUTH_USER ?? DEFAULT_USER_ID;
// F24 — ne jamais embarquer le mot de passe dans le bundle EXPO_PUBLIC_*.
// Le mot de passe se saisit à l'écran (setAuthCredentials) ; le jeton reste en mémoire.
let _sessionUser = AUTH_USER;
let _sessionPassword: string | null = null;

let _token: string | null = null;
let _loginPromise: Promise<string | null> | null = null;

/** Enregistre identifiants saisis (pas via EXPO_PUBLIC_AUTH_PASSWORD). */
export function setAuthCredentials(userId: string, password: string): void {
  _sessionUser = (userId || AUTH_USER).trim() || AUTH_USER;
  _sessionPassword = password || null;
  _token = null;
}

export function clearAuthSession(): void {
  _sessionPassword = null;
  _token = null;
}

export function hasAuthCredentials(): boolean {
  return Boolean(_sessionPassword);
}

export type ChatReply = {
  ok: boolean;
  intent: string;
  session_id: string;
  audio_url: string | null;
  result: { reply?: string; message?: string; [k: string]: unknown };
};

const AUTH_401 =
  "Authentification refusée (HTTP 401). Connecte-toi avec le compte backend (pas de mot de passe dans le bundle).";

const AUTH_REQUIRED =
  "Connexion requise : saisis utilisateur et mot de passe (jamais EXPO_PUBLIC_AUTH_PASSWORD).";

function err(res: Response, fallback: string): Error {
  if (res.status === 401) return new Error(AUTH_401);
  return new Error(`${fallback} (HTTP ${res.status})`);
}

export async function login(
  user_id = _sessionUser,
  password: string | null = _sessionPassword,
): Promise<string | null> {
  if (!password) {
    throw new Error(AUTH_REQUIRED);
  }
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id, password }),
  });
  if (res.status === 401) throw new Error(AUTH_401);
  if (!res.ok) throw err(res, "échec login");
  const data = await res.json();
  if (data?.auth_disabled) {
    _token = null;
    return null;
  }
  _token = typeof data?.token === "string" ? data.token : null;
  if (!_token) throw new Error("login sans token");
  _sessionUser = user_id;
  _sessionPassword = password;
  return _token;
}

/** Assure un Bearer valide (credentials saisis, jamais le bundle). */
export async function ensureAuth(): Promise<void> {
  if (_token) return;
  if (!_sessionPassword) {
    throw new Error(AUTH_REQUIRED);
  }
  if (!_loginPromise) {
    _loginPromise = login(_sessionUser, _sessionPassword).finally(() => {
      _loginPromise = null;
    });
  }
  await _loginPromise;
}

async function apiFetch(input: string, init: RequestInit = {}): Promise<Response> {
  const publicCall =
    input.includes("/health") ||
    input.includes("/auth/login") ||
    input.includes("/auth/status");
  if (!publicCall) {
    await ensureAuth();
  }
  const headers = new Headers(init.headers || {});
  if (_token) headers.set("Authorization", `Bearer ${_token}`);
  let res = await fetch(input, { ...init, headers });
  if (res.status === 401 && !publicCall) {
    _token = null;
    await ensureAuth();
    const headers2 = new Headers(init.headers || {});
    if (_token) headers2.set("Authorization", `Bearer ${_token}`);
    res = await fetch(input, { ...init, headers: headers2 });
  }
  return res;
}

/** GET /health — true si l'API répond (timeout 2 s). */
export async function ping(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/health`, {
      signal: AbortSignal.timeout(2000),
    });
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
  const res = await apiFetch(`${API_BASE}/chat`, {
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

// ---------------------------------------------------------------- Sessions chat

export type SessionSummary = {
  id: string;
  title: string;
  preview?: string;
  turn_count?: number;
  updated_at?: string;
  created_at?: string;
  project_id?: string | null;
};

export type SessionDetail = SessionSummary & {
  turns: Array<{ role: string; content: string; intent?: string }>;
};

/** Id local (brouillon) — la ligne Postgres apparaît au 1er message. */
export function newSessionId(): string {
  const hex = "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
  return hex;
}

/** GET /sessions — historique (scope=all par défaut côté mobile). */
export async function listSessions(
  opts: {
    user_id?: string;
    project_id?: string | null;
    scope?: "base" | "project" | "all";
  } = {},
): Promise<SessionSummary[]> {
  const q = new URLSearchParams({
    user_id: opts.user_id ?? DEFAULT_USER_ID,
    scope: opts.scope ?? (opts.project_id ? "project" : "all"),
  });
  if (opts.project_id) q.set("project_id", opts.project_id);
  const res = await apiFetch(`${API_BASE}/sessions?${q}`);
  if (!res.ok) throw err(res, "sessions indisponibles");
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "sessions indisponibles");
  return Array.isArray(data.data) ? data.data : [];
}

/** GET /sessions/{id} — tours pour recharger un fil. */
export async function getSession(sessionId: string): Promise<SessionDetail> {
  const res = await apiFetch(
    `${API_BASE}/sessions/${encodeURIComponent(sessionId)}`,
  );
  if (!res.ok) throw err(res, "session introuvable");
  const data = await res.json();
  if (!data?.ok || !data.data) throw new Error(data?.error ?? "session introuvable");
  return data.data as SessionDetail;
}

/** DELETE /sessions/{id} */
export async function deleteSession(sessionId: string): Promise<void> {
  const res = await apiFetch(
    `${API_BASE}/sessions/${encodeURIComponent(sessionId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw err(res, "échec suppression session");
}

/** URL absolue d'un chemin relatif renvoyé par l'API (/tts/audio/…, /documents/…/file). */
export function absoluteUrl(path: string | null | undefined): string | null {
  if (!path) return null;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  return `${API_BASE}${path.startsWith("/") ? "" : "/"}${path}`;
}

/** POST /stt — upload audio local → texte Whisper. */
export async function transcribeAudio(
  fileUri: string,
  opts: { filename?: string; language?: string; user_id?: string } = {},
): Promise<{ ok: boolean; text: string; error?: string }> {
  const { uploadAsync, FileSystemUploadType } = await import(
    "expo-file-system/legacy"
  );
  await ensureAuth();
  const parameters: Record<string, string> = {
    user_id: opts.user_id ?? DEFAULT_USER_ID,
  };
  if (opts.language) parameters.language = opts.language;
  const headers: Record<string, string> = {};
  if (_token) headers.Authorization = `Bearer ${_token}`;

  const uri =
    fileUri.startsWith("file:") || fileUri.includes("://")
      ? fileUri
      : `file://${fileUri}`;

  const uploadOnce = () =>
    uploadAsync(`${API_BASE}/stt`, uri, {
      httpMethod: "POST",
      uploadType: FileSystemUploadType.MULTIPART,
      fieldName: "file",
      mimeType: "audio/m4a",
      parameters,
      headers,
    });

  let result = await uploadOnce();
  if (result.status === 401) {
    _token = null;
    await ensureAuth();
    if (_token) headers.Authorization = `Bearer ${_token}`;
    result = await uploadOnce();
  }
  if (result.status < 200 || result.status >= 300) {
    throw new Error(`échec STT (HTTP ${result.status})`);
  }
  let data: {
    ok?: boolean;
    text?: string;
    summary?: string;
    error?: string;
    data?: Array<{ text?: string }>;
  };
  try {
    data = JSON.parse(result.body);
  } catch {
    throw new Error("échec STT (réponse invalide)");
  }
  const text = (
    data.text ||
    data.data?.[0]?.text ||
    data.summary ||
    ""
  ).trim();
  return {
    ok: Boolean(data.ok !== false && text),
    text,
    error: data.error,
  };
}

/** POST /tts — texte → URL audio Piper. */
export async function synthesizeSpeech(
  text: string,
  opts: { voice?: string } = {},
): Promise<string | null> {
  const res = await apiFetch(`${API_BASE}/tts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, voice: opts.voice }),
  });
  if (!res.ok) throw err(res, "échec TTS");
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "échec TTS");
  return absoluteUrl(data.audio_url as string | undefined);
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
  const res = await apiFetch(`${API_BASE}/perception?${q}`);
  if (!res.ok) throw err(res, "journal indisponible");
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error ?? "journal indisponible");
  return data.data as PerceptionJournal;
}

/** POST /perception/run — déclenchement manuel des jobs arrivés à échéance. */
export async function runPerceptionNow(opts: { user_id?: string } = {}) {
  const res = await apiFetch(`${API_BASE}/perception/run`, {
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
  const res = await apiFetch(`${API_BASE}/system`);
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
  const res = await apiFetch(`${API_BASE}/perception`, {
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
  const res = await apiFetch(`${API_BASE}/perception/${encodeURIComponent(jobId)}?${q}`, {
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
  const res = await apiFetch(`${API_BASE}/memory/facts?${q.toString()}`);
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
  const res = await apiFetch(`${API_BASE}/memory/facts`, {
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
  const res = await apiFetch(`${API_BASE}/memory/facts/resolve`, {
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
  const res = await apiFetch(`${API_BASE}/memory/candidates?${q}`);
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
  const res = await apiFetch(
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
  const res = await apiFetch(`${API_BASE}/causality?${q}`);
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
  const res = await apiFetch(`${API_BASE}/causality/actions?${q}`);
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
  const res = await apiFetch(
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

/** Capteurs téléphone → sandbox physique (hors DigitalState). */
export async function physPhoneSample(
  samples: Array<Record<string, unknown>>,
  opts: {
    user_id?: string;
    symbolize?: boolean;
    obs_id?: string | null;
  } = {},
) {
  const res = await apiFetch(`${API_BASE}/world/phys/phone/sample`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: opts.user_id ?? DEFAULT_USER_ID,
      samples,
      symbolize: Boolean(opts.symbolize),
      obs_id: opts.obs_id || undefined,
    }),
  });
  if (!res.ok) throw err(res, "échec sample physique téléphone");
  return res.json();
}

export async function physPhoneStatus(opts: { user_id?: string; limit?: number } = {}) {
  const q = new URLSearchParams({
    user_id: opts.user_id ?? DEFAULT_USER_ID,
    limit: String(opts.limit ?? 10),
  });
  const res = await apiFetch(`${API_BASE}/world/phys/phone?${q}`);
  if (!res.ok) throw err(res, "échec status phys phone");
  return res.json();
}

/**
 * Socket du prototype de suivi live.
 * Handshake `{type:"hello", token, user_id}` puis frames `{type:"frame", jpeg_b64}`.
 * Le serveur renvoie `{type:"detections", labels:[{track_id, objet_id, label, box}]}`.
 */
export function openVisionLiveSocket(): Promise<WebSocket> {
  return new Promise((resolve, reject) => {
    let settled = false;
    const fail = (error: Error) => {
      if (settled) return;
      settled = true;
      reject(error);
    };
    void ensureAuth()
      .then(() => {
        const base = API_BASE.replace(/^http/i, "ws");
        const ws = new WebSocket(`${base}/perception/vision/stream`);
        const timer = setTimeout(() => {
          fail(new Error("socket vision : délai dépassé"));
          try {
            ws.close();
          } catch {
            /* ignore */
          }
        }, 8000);
        ws.onopen = () => {
          ws.send(
            JSON.stringify({
              type: "hello",
              user_id: DEFAULT_USER_ID,
              token: _token,
            }),
          );
        };
        ws.onmessage = (ev) => {
          clearTimeout(timer);
          let data: { ok?: boolean; type?: string; error?: string; auth_required?: boolean };
          try {
            data = JSON.parse(String(ev.data));
          } catch {
            fail(new Error("socket vision : réponse illisible"));
            ws.close();
            return;
          }
          if (data.auth_required || data.error === "non authentifié") {
            fail(new Error(AUTH_401));
            ws.close();
            return;
          }
          if (data.type === "ready" && data.ok) {
            if (settled) return;
            settled = true;
            ws.onmessage = null;
            resolve(ws);
            return;
          }
          fail(new Error(data.error || "socket vision refusée"));
          ws.close();
        };
        ws.onerror = () => {
          clearTimeout(timer);
          fail(new Error(`socket vision injoignable (${API_BASE})`));
        };
      })
      .catch((e: unknown) => {
        fail(e instanceof Error ? e : new Error(AUTH_401));
      });
  });
}

/** MVP-2.0 — upload capture → observation (+ analyse optionnelle).
 *
 * Expo 58 / WinterCG FormData refuse `{ uri, name, type }` (erreur
 * « Unsupported FormDataPart »). On passe par `uploadAsync` multipart.
 */
export async function visionObserve(
  uri: string,
  opts: {
    user_id?: string;
    filename?: string;
    track_id?: string;
    analyze?: boolean;
    /** Écriture graphe (défaut false — Live track seulement). */
    propose?: boolean;
  } = {},
) {
  const { uploadAsync, FileSystemUploadType } = await import(
    "expo-file-system/legacy"
  );

  await ensureAuth();

  const parameters: Record<string, string> = {
    user_id: opts.user_id ?? DEFAULT_USER_ID,
    analyze: opts.analyze ? "true" : "false",
    propose: opts.propose ? "true" : "false",
  };
  if (opts.track_id) parameters.track_id = opts.track_id;
  // hint serveur / logs — le vrai fichier vient de l'uri
  if (opts.filename) parameters.filename = opts.filename;

  const headers: Record<string, string> = {};
  if (_token) headers.Authorization = `Bearer ${_token}`;

  const fileUri =
    uri.startsWith("file:") || uri.includes("://") ? uri : `file://${uri}`;

  const uploadOnce = () =>
    uploadAsync(`${API_BASE}/perception/vision/observe`, fileUri, {
      httpMethod: "POST",
      uploadType: FileSystemUploadType.MULTIPART,
      fieldName: "file",
      mimeType: "image/jpeg",
      parameters,
      headers,
    });

  let result = await uploadOnce();
  if (result.status === 401) {
    _token = null;
    await ensureAuth();
    if (_token) headers.Authorization = `Bearer ${_token}`;
    result = await uploadOnce();
  }

  if (result.status === 401) throw new Error(AUTH_401);
  if (result.status < 200 || result.status >= 300) {
    throw new Error(`échec observation vision (HTTP ${result.status})`);
  }
  try {
    return JSON.parse(result.body);
  } catch {
    throw new Error("échec observation vision (réponse invalide)");
  }
}

export async function visionPriors(
  opts: { user_id?: string; contexte?: string } = {},
) {
  const q = new URLSearchParams({
    user_id: opts.user_id ?? DEFAULT_USER_ID,
    contexte: opts.contexte ?? "bureau",
  });
  const res = await apiFetch(`${API_BASE}/perception/vision/priors?${q}`);
  if (!res.ok) throw err(res, "échec priors vision");
  return res.json();
}

/** Enregistre la dernière observation YOLO(+DeepSORT) dans le graphe. */
export async function visionCommit(
  opts: { user_id?: string; obs_id?: string } = {},
) {
  const res = await apiFetch(`${API_BASE}/perception/vision/commit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: opts.user_id ?? DEFAULT_USER_ID,
      obs_id: opts.obs_id,
    }),
  });
  if (!res.ok) throw err(res, "échec enregistrement vision");
  return res.json();
}

export async function visionTrack(
  track_id: string,
  opts: {
    user_id?: string;
    label?: string;
    gone?: boolean;
    score?: number;
    box?: number[];
    objet_id?: string;
  } = {},
) {
  const res = await apiFetch(`${API_BASE}/perception/vision/track`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: opts.user_id ?? DEFAULT_USER_ID,
      track_id,
      label: opts.label,
      gone: opts.gone ?? false,
      score: opts.score,
      box: opts.box,
      objet_id: opts.objet_id,
    }),
  });
  if (!res.ok) throw err(res, "échec track vision");
  return res.json();
}

export async function visionObservations(
  opts: { user_id?: string; limit?: number } = {},
) {
  const q = new URLSearchParams({
    user_id: opts.user_id ?? DEFAULT_USER_ID,
    limit: String(opts.limit ?? 20),
  });
  const res = await apiFetch(`${API_BASE}/perception/vision/observations?${q}`);
  if (!res.ok) throw err(res, "échec liste observations");
  return res.json();
}

/** MVP-2.4 — inventaire scène depuis graphe/tracks. */
export async function visionScene(
  opts: { user_id?: string; query?: string } = {},
) {
  const q = new URLSearchParams({
    user_id: opts.user_id ?? DEFAULT_USER_ID,
    query: opts.query ?? "",
  });
  const res = await apiFetch(`${API_BASE}/perception/vision/scene?${q}`);
  if (!res.ok) throw err(res, "échec inventaire scène");
  return res.json();
}

/** MVP-2.2/2.4 — faut-il reclasser ce track ? */
export async function visionTrackReanalyze(
  track_id: string,
  opts: { user_id?: string } = {},
) {
  const q = new URLSearchParams({
    user_id: opts.user_id ?? DEFAULT_USER_ID,
  });
  const res = await apiFetch(
    `${API_BASE}/perception/vision/track/${encodeURIComponent(track_id)}/reanalyze?${q}`,
  );
  if (!res.ok) throw err(res, "échec check reanalyze");
  return res.json();
}

// --- Palier 1 iPhone : capteurs → faits physiques (backend world/physical_sensors.py)

export type SensorBatch = {
  device: string;
  accel_unit: "g" | "m/s2";
  samples: {
    accelerometer?: Array<{ t: number; x: number; y: number; z: number }>;
    gyroscope?: Array<{ t: number; x: number; y: number; z: number }>;
    magnetometer?: Array<{ t: number; x: number; y: number; z: number }>;
    barometer?: Array<{ t: number; pressure_hpa: number; relative_altitude_m: number | null }>;
    location?: Array<{ t: number; lat: number; lon: number; accuracy_m: number | null; speed_ms: number | null }>;
  };
};

export type PhysicalFact = {
  pred: string;
  args: string[];
  value: string;
  confidence: number;
  source: string;
  observed_at: number;
  ttl_s: number;
  expires_at: number;
  detail?: Record<string, unknown>;
};

export type PhysicalContradiction = {
  kind: string;
  attribut: string;
  detail: string;
  facts: string[];
};

/** POST /world/physical/sensors — un lot de capteurs, renvoie les faits résumés. */
export async function postPhysicalSensors(
  batch: SensorBatch,
  opts: { user_id?: string } = {},
): Promise<{ ok: boolean; facts: PhysicalFact[]; contradictions: PhysicalContradiction[]; n_samples: number }> {
  const q = `user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}`;
  const res = await apiFetch(`${API_BASE}/world/physical/sensors?${q}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(batch),
  });
  if (!res.ok) throw err(res, "capteurs refusés");
  return res.json();
}

/** GET /world/physical/facts — faits physiques encore valides. */
export async function getPhysicalFacts(
  opts: { user_id?: string } = {},
): Promise<{ ok: boolean; facts: PhysicalFact[]; contradictions: PhysicalContradiction[] }> {
  const q = `user_id=${encodeURIComponent(opts.user_id ?? DEFAULT_USER_ID)}`;
  const res = await apiFetch(`${API_BASE}/world/physical/facts?${q}`);
  if (!res.ok) throw err(res, "faits physiques indisponibles");
  return res.json();
}
