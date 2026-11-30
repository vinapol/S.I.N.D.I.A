import { formatAssistant, sendChat, uploadDocument } from "../api/index";
import {
  isVoiceOn,
  playUrlWithLipSync,
  simulateSpeech,
} from "../api/voice";
import type { Msg } from "../types/chat";

export function push(
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>,
  role: Msg["role"],
  text: string,
  intent?: string,
) {
  setMessages((m) => [...m, { id: crypto.randomUUID(), role, text, intent }]);
}

export async function uploadThenChat(
  file: File | null,
  text: string,
  sessionId: string,
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>,
  onDone?: () => Promise<void>,
  projectId?: string | null,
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
  // Lip-sync : audio TTS si dispo, sinon mâchoire simulée sur le texte
  if (voice && data.audio_url) {
    void playUrlWithLipSync(String(data.audio_url));
  } else {
    simulateSpeech(reply);
  }
  await onDone?.();
}
