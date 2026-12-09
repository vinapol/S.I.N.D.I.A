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
  "SHEET_QUERY",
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

export type PendingWorkspaceDoc = {
  id: string;
  title?: string;
  filename: string;
  /** Contenu artefact Workspace (pas de doc DB) — joint inline. */
  body?: string;
};

export async function uploadThenChat(
  file: File | null,
  text: string,
  sessionId: string,
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>,
  onDone?: () => Promise<void>,
  projectId?: string | null,
  onDocumentsChanged?: () => void,
  workspaceDoc?: PendingWorkspaceDoc | null,
  onUsage?: (usage: {
    prompt_tokens?: number;
    completion_tokens?: number;
    total_tokens?: number;
  }) => void,
) {
  let title: string | undefined;
  let jointTag: string | undefined;
  let artefactBlock: string | undefined;
  if (workspaceDoc?.id) {
    const fname = workspaceDoc.filename || workspaceDoc.title || "document";
    title = workspaceDoc.title || fname;
    // Doc DB : joint id seul (le backend injecte le texte → évite HTTP 422 max_length).
    // Artefact inline : corps dans le message.
    const hasRealDocId = !/^(?:artifact|art):/i.test(workspaceDoc.id);
    if (hasRealDocId) {
      jointTag = `[joint: ${fname} | id=${workspaceDoc.id}]`;
    } else if (workspaceDoc.body) {
      const body = workspaceDoc.body.slice(0, 12000);
      artefactBlock = [
        `--- Contenu joint : ${fname} ---`,
        body,
        "--- Fin joint ---",
      ].join("\n");
    }
    const isInline = Boolean(artefactBlock) && !hasRealDocId;
    if (!text) {
      push(
        setMessages,
        "assistant",
        isInline
          ? `OK — j’ai l’artefact « ${title} » sous les yeux. Qu’est-ce que tu veux en faire ?`
          : `Document « ${title} » sélectionné. Dis-moi ce que tu veux en faire.`,
      );
      return;
    }
  } else if (file) {
    const up = await uploadDocument(file);
    if (!up.ok) {
      push(setMessages, "assistant", `Échec upload : ${up.error || "inconnu"}`);
      return;
    }
    title = up.data?.title || file.name;
    const fname = up.data?.filename || file.name;
    const docId = up.data?.id;
    // Marqueur serveur : extension (.xlsx…) + id pour sheet_query / DOC
    jointTag = docId
      ? `[joint: ${fname} | id=${docId}]`
      : `[joint: ${fname}]`;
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
  // Instruction EN TÊTE (SEARCH_WEB / FILL_RELATIONS) ; joint + contenu ensuite.
  const tail = [jointTag, artefactBlock].filter(Boolean).join("\n\n");
  const payload = tail
    ? `${text}\n\n${tail}`
    : title
      ? `${text}\n\n(à propos du document « ${title} »)`
      : text;
  const data = await sendChat(payload, { sessionId, voice, projectId });
  const usage =
    data.usage ||
    (data.result && typeof data.result === "object"
      ? (data.result as { usage?: typeof data.usage }).usage
      : undefined);
  if (usage) onUsage?.(usage);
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
