import { FormEvent, useState } from "react";
import type { Msg } from "../types/chat";
import { push, uploadThenChat } from "./chatSendHelpers";

type Opts = {
  sessionId: string;
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>;
  onDone?: () => Promise<void>;
};

export function useChatSend({ sessionId, setMessages, onDone }: Opts) {
  const [input, setInput] = useState("");
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const text = input.trim();
    const file = pendingFile;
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
      await uploadThenChat(file, text, sessionId, setMessages, onDone);
    } catch (err) {
      push(
        setMessages,
        "assistant",
        `Connexion échouée : ${err instanceof Error ? err.message : String(err)}`,
      );
    } finally {
      setLoading(false);
    }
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
    injectExchange,
  };
}
