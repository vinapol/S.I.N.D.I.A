// Voix (Pocket TTS côté backend) — interrupteur persisté + lecture audio.

const VOICE_KEY = "sindia_voice";

export function isVoiceOn(): boolean {
  try {
    return localStorage.getItem(VOICE_KEY) === "1";
  } catch {
    return false;
  }
}

export function setVoiceOn(on: boolean) {
  try {
    localStorage.setItem(VOICE_KEY, on ? "1" : "0");
  } catch {
    // stockage indisponible : levier sans effet
  }
}

export function playUrl(url: string) {
  try {
    void new Audio(url).play().catch(() => {});
  } catch {
    // lecture impossible (autoplay bloqué…) : silencieux
  }
}

export async function speakText(text: string): Promise<void> {
  const res = await fetch("/tts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (data?.ok && data.audio_url) playUrl(data.audio_url);
}
