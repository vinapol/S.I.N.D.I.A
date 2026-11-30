import { FormEvent, useState } from "react";
import { setLlmMode } from "../api/llmRuntime";
import type { Msg } from "../types/chat";
import { push, uploadThenChat } from "./chatSendHelpers";

type Opts = {
  sessionId: string;
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>;
  onDone?: () => Promise<void>;
  /** Refresh liste Documents (poll léger) après création / upload. */
  onDocumentsChanged?: () => void;
  projectId?: string | null;
};

export function useChatSend({
  sessionId,
  setMessages,
  onDone,
  onDocumentsChanged,
  projectId,
}: Opts) {
  const [input, setInput] = useState("");
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);

  async function sendText(rawText: string, file: File | null = pendingFile) {
    const text = rawText.trim();
    if ((!text && !file) || loading) return;
    const label = file
      ? text
        ? `📎 ${file.name}\n${text}`
        : `📎 Enregistrer : ${file.name}`
      : text;
    setInput("");
    setPendingFile(null);
    push(setMessages, "user", label);
    setLoading(true);
    try {
      // Chat principal = instruct (décharge le coder si besoin)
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
    await sendText(input, pendingFile);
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
    loading,
    submit,
    sendText,
    injectExchange,
  };
}
