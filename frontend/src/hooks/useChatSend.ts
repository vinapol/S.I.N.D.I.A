import { FormEvent, useCallback, useState } from "react";
import { setLlmMode } from "../api/llmRuntime";
import type { Msg } from "../types/chat";
import {
  push,
  uploadThenChat,
  type PendingWorkspaceDoc,
} from "./chatSendHelpers";

type Opts = {
  sessionId: string;
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>;
  onDone?: () => Promise<void>;
  /** Refresh liste Documents (poll léger) après création / upload. */
  onDocumentsChanged?: () => void;
  projectId?: string | null;
  /** Doc ouvert dans le workspace → joint auto si pas déjà pending. */
  getOpenDoc?: () => PendingWorkspaceDoc | null;
  onUsage?: (usage: {
    prompt_tokens?: number;
    completion_tokens?: number;
    total_tokens?: number;
  }) => void;
};

export function useChatSend({
  sessionId,
  setMessages,
  onDone,
  onDocumentsChanged,
  projectId,
  getOpenDoc,
  onUsage,
}: Opts) {
  const [input, setInput] = useState("");
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [pendingDoc, setPendingDoc] = useState<PendingWorkspaceDoc | null>(
    null,
  );
  const [loading, setLoading] = useState(false);

  const discussDoc = useCallback((doc: PendingWorkspaceDoc) => {
    setPendingFile(null);
    setPendingDoc(doc);
  }, []);

  async function sendText(
    rawText: string,
    file: File | null = pendingFile,
    doc: PendingWorkspaceDoc | null = pendingDoc,
  ) {
    const text = rawText.trim();
    const openDoc = !doc && !file ? getOpenDoc?.() ?? null : null;
    const effectiveDoc = doc ?? openDoc;
    if ((!text && !file && !effectiveDoc) || loading) return;
    const label = file
      ? text
        ? `📎 ${file.name}\n${text}`
        : `📎 Enregistrer : ${file.name}`
      : effectiveDoc
        ? text
          ? `📎 ${effectiveDoc.filename || effectiveDoc.title}\n${text}`
          : `📎 Document : ${effectiveDoc.filename || effectiveDoc.title}`
        : text;
    setInput("");
    setPendingFile(null);
    setPendingDoc(null);
    push(setMessages, "user", label);
    setLoading(true);
    try {
      try {
        await setLlmMode("chat", false);
      } catch {
        /* bascule best-effort */
      }
      await uploadThenChat(
        file,
        text,
        sessionId,
        setMessages,
        onDone,
        projectId,
        onDocumentsChanged,
        effectiveDoc,
        onUsage,
      );
    } catch (err) {
      const raw = err instanceof Error ? err.message : String(err);
      const soft =
        /failed to fetch|networkerror|backend|502|503/i.test(raw)
          ? "Backend indisponible un instant — réessaie, il se relance tout seul."
          : raw;
      push(setMessages, "assistant", `Connexion échouée : ${soft}`);
    } finally {
      setLoading(false);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    await sendText(input, pendingFile, pendingDoc);
  }

  function injectExchange(userText: string, reply: string) {
    push(setMessages, "user", userText);
    push(setMessages, "assistant", reply);
  }

  return {
    input,
    setInput,
    pendingFile,
    setPendingFile,
    pendingDoc,
    setPendingDoc,
    discussDoc,
    loading,
    submit,
    sendText,
    injectExchange,
  };
}
