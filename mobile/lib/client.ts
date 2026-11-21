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
