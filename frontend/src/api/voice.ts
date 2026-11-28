// Voix (Piper TTS côté backend) — interrupteur persisté + lecture audio.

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
  try {
    window.dispatchEvent(new CustomEvent("sindia-voice", { detail: on }));
  } catch {
    /* ignore */
  }
}

export function playUrl(url: string) {
  try {
    void new Audio(url).play().catch(() => {});
  } catch {
    // lecture impossible (autoplay bloqué…) : silencieux
  }
}

/** Bip d'attention (Web Audio) avant une annonce externe. */
export function playAttentionChime(durationMs = 280): Promise<void> {
  return new Promise((resolve) => {
    try {
      const Ctx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext: typeof AudioContext })
          .webkitAudioContext;
      const ctx = new Ctx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(1320, ctx.currentTime + 0.12);
      gain.gain.setValueAtTime(0.0001, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.22, ctx.currentTime + 0.02);
      gain.gain.exponentialRampToValueAtTime(
        0.0001,
        ctx.currentTime + durationMs / 1000,
      );
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + durationMs / 1000 + 0.02);
      window.setTimeout(() => {
        void ctx.close().catch(() => {});
        resolve();
      }, durationMs + 60);
    } catch {
      resolve();
    }
  });
}

export async function speakText(text: string): Promise<void> {
  const trimmed = text.trim();
  if (!trimmed) return;
  const res = await fetch("/tts", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: trimmed.slice(0, 800) }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (data?.ok && data.audio_url) {
    await new Promise<void>((resolve) => {
      try {
        const audio = new Audio(data.audio_url);
        audio.onended = () => resolve();
        audio.onerror = () => resolve();
        void audio.play().catch(() => resolve());
      } catch {
        resolve();
      }
    });
  }
}

/** Chime puis TTS — pour alertes perception externe. */
export async function speakAlert(text: string): Promise<void> {
  await playAttentionChime();
  await speakText(text);
}
