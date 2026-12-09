import { fetchJsonRetry, httpErrorMessage } from "./fetchRetry";
import { DEFAULT_USER_ID } from "../lib/identity";

export type ChatTokenUsage = {
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
};

export type ChatResponse = {
  ok: boolean;
  intent?: string;
  payload?: Record<string, unknown>;
  result?: Record<string, unknown>;
  session_id?: string;
  audio_url?: string | null;
  stage?: string;
  error?: string;
  message?: string;
  usage?: ChatTokenUsage;
};

export async function sendChat(
  message: string,
  opts: {
    userId?: string;
    sessionId: string;
    voice?: boolean;
    projectId?: string | null;
  },
): Promise<ChatResponse> {
  // Offres longues / rédaction : parse+chitchat peut dépasser 2 min
  const res = await fetchJsonRetry(
    "/chat",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        user_id: opts.userId ?? DEFAULT_USER_ID,
        session_id: opts.sessionId,
        voice: opts.voice ?? false,
        project_id: opts.projectId || null,
      }),
    },
    5,
    180_000,
  );
  if (!res.ok) throw new Error(httpErrorMessage(res));
  return res.json();
}

export function formatAssistant(data: ChatResponse): string {
  const result = data.result ?? {};
  if (typeof result.reply === "string" && result.reply.trim()) {
    return result.reply;
  }
  if (!data.ok) {
    return (
      (typeof result.message === "string" && result.message) ||
      data.error ||
      data.message ||
      "Erreur"
    );
  }
  if (typeof result.message === "string") return result.message;
  return "OK.";
}
