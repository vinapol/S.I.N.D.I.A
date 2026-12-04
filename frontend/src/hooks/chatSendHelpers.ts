import {
  formatAssistant,
  sendChat,
  uploadDocument,
  type ChatResponse,
} from "../api/index";
import {
  isVoiceOn,
  playUrlWithLipSync,
  simulateSpeech,
} from "../api/voice";
import type { Msg } from "../types/chat";

/** Intents backend qui écrivent dans la bibliothèque Documents. */
const DOC_WRITE_INTENTS = new Set([
  "CREATE_STRUCTURED_DOCUMENT",
  "SAVE_DOCUMENT",
  "RESEARCH_AND_DOCUMENT",
  "REVISE_STRUCTURED_DOCUMENT",
  "APPLY_STRUCTURED_DOCUMENT_ACTIONS",
  "APPROVE_STRUCTURED_DOCUMENT",
]);

const DOC_CREATED_REPLY_RE =
  /Document structuré|document[s]?\s+[«"].+?[»"]\s+enregistr|Tu le retrouves dans Documents|fichier\(s\)\s*(enregistr|sauvé|créé)|saved\b/i;

export function push(
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>,
  role: Msg["role"],
  text: string,
  intent?: string,
) {
  setMessages((m) => [...m, { id: crypto.randomUUID(), role, text, intent }]);
}

/** True si la réponse chat a (très probablement) créé / modifié des documents. */
export function chatTouchedDocuments(
  data: ChatResponse,
  replyText?: string,
): boolean {
  const intent = (data.intent || "").toUpperCase();
  if (DOC_WRITE_INTENTS.has(intent)) return true;

  const result = data.result ?? {};
  if (Array.isArray(result.saved) && result.saved.length > 0) return true;
  if (typeof result.document_id === "string" && result.document_id.trim()) {
    return true;
  }

  const reply =
    (typeof replyText === "string" && replyText) ||
    (typeof result.reply === "string" && result.reply) ||
    (typeof result.message === "string" && result.message) ||
    "";
  return DOC_CREATED_REPLY_RE.test(reply);
}

export async function uploadThenChat(
  file: File | null,
  text: string,
  sessionId: string,
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>,
  onDone?: () => Promise<void>,
  projectId?: string | null,
  onDocumentsChanged?: () => void,
) {
  let title: string | undefined;
  if (file) {
    const up = await uploadDocument(file);
    if (!up.ok) {
      push(setMessages, "assistant", `Échec upload : ${up.error || "inconnu"}`);
      return;
    }
    title = up.data?.title || file.name;
    await onDone?.();
    onDocumentsChanged?.();
    if (!text) {
      push(
        setMessages,
        "assistant",
        `Document « ${title} » enregistré. Tu le retrouves dans Documents.`,
      );
      return;
    }
  }
  const voice = isVoiceOn();
  const data = await sendChat(
    title ? `à propos du document « ${title} » : ${text}` : text,
    { sessionId, voice, projectId },
  );
  const reply = formatAssistant(data);
  push(setMessages, "assistant", reply, data.intent);
  // Lip-sync : toujours animer la bouche ; audio TTS en plus si VOIX ON
  if (voice && data.audio_url) {
    void playUrlWithLipSync(String(data.audio_url));
  } else {
    simulateSpeech(reply);
  }
  // Filet : si VOIX OFF ou pas d’URL, simulateSpeech déjà appelé ;
  // si audio mais analyseur muet, la simu courte couvre le début.
  if (voice && data.audio_url) {
    simulateSpeech(reply.slice(0, 80));
  }
  await onDone?.();
  if (chatTouchedDocuments(data, reply)) {
    onDocumentsChanged?.();
  }
}
