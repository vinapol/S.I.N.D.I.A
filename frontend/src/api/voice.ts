// Voix (Piper TTS côté backend) — interrupteur persisté + lecture audio + niveau pour lip-sync.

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

/** lib.dom exige Uint8Array<ArrayBuffer>, pas ArrayBufferLike (SharedArrayBuffer). */
type TimeDomain = Uint8Array<ArrayBuffer>;

function timeDomain(size: number): TimeDomain {
  return new Uint8Array(new ArrayBuffer(size));
}

type SpeechTap = {
  audio: HTMLAudioElement;
  ctx: AudioContext;
  analyser: AnalyserNode;
  data: TimeDomain;
};

let tap: SpeechTap | null = null;
let speaking = false;
/** Fin de la simu mâchoire (sans audio). */
let simUntil = 0;
let simTimer: ReturnType<typeof setTimeout> | null = null;
/** Niveau lissé 0..1 pour mouth_open. */
let speechLevel = 0;

function emitEnd() {
  try {
    window.dispatchEvent(new CustomEvent("sindia-speak-end"));
  } catch {
    /* ignore */
  }
}

function emitStart() {
  try {
    window.dispatchEvent(new CustomEvent("sindia-speak-start"));
  } catch {
    /* ignore */
  }
}

function clearSim() {
  if (simTimer) {
    clearTimeout(simTimer);
    simTimer = null;
  }
  simUntil = 0;
}

function clearTap() {
  speaking = false;
  speechLevel = 0;
  clearSim();
  if (tap) {
    try {
      tap.audio.pause();
      tap.audio.removeAttribute("src");
      tap.audio.load();
    } catch {
      /* ignore */
    }
    void tap.ctx.close().catch(() => {});
    tap = null;
  }
  emitEnd();
}

/** True si un TTS / simu est en cours. */
export function isSpeaking(): boolean {
  return speaking || performance.now() < simUntil;
}

/**
 * Amplitude vocale 0..1 (lissée) — pour morph `mouth_open`.
 * À appeler chaque frame depuis l’avatar.
 */
export function getSpeechLevel(): number {
  const now = performance.now();

  // Simulation (réponse texte sans audio) — amplitude haute pour morph plat
  if (now < simUntil) {
    const t = now / 1000;
    const raw =
      0.45 +
      0.55 *
        Math.abs(Math.sin(t * 14.0)) *
        (0.4 + 0.6 * Math.abs(Math.sin(t * 21.0)));
    speechLevel = speechLevel * 0.25 + raw * 0.75;
    return speechLevel;
  }

  if (!tap || !speaking) {
    speechLevel *= 0.82;
    if (speechLevel < 0.02) speechLevel = 0;
    return speechLevel;
  }

  const { analyser, data } = tap;
  analyser.getByteTimeDomainData(data);
  let sum = 0;
  for (let i = 0; i < data.length; i++) {
    const v = (data[i]! - 128) / 128;
    sum += v * v;
  }
  const rms = Math.sqrt(sum / data.length);
  // Sensibilité accrue pour lip-sync avatar
  const raw = Math.min(1, Math.max(0, (rms - 0.01) * 14));
  speechLevel = speechLevel * 0.4 + raw * 0.6;
  return speechLevel;
}

/**
 * Fait bouger la mâchoire sans audio (durée ≈ longueur du texte).
 */
export function simulateSpeech(text: string) {
  const trimmed = text.trim();
  if (!trimmed) return;
  if (tap) {
    try {
      tap.audio.pause();
    } catch {
      /* ignore */
    }
    void tap.ctx.close().catch(() => {});
    tap = null;
  }
  clearSim();
  speaking = false;
  const ms = Math.min(14000, Math.max(1400, trimmed.length * 58));
  simUntil = performance.now() + ms;
  speechLevel = 0.2;
  emitStart();
  simTimer = setTimeout(() => {
    simTimer = null;
    simUntil = 0;
    speechLevel = 0;
    emitEnd();
  }, ms + 40);
}

export function playUrl(url: string) {
  void playUrlWithLipSync(url);
}

/** Lecture TTS avec analyseur → lip-sync. */
export async function playUrlWithLipSync(url: string): Promise<void> {
  clearTap();
  const audio = new Audio(url);
  // Même origine : pas besoin de CORS ; anonymous peut casser sans headers
  try {
    audio.crossOrigin = "use-credentials";
  } catch {
    /* ignore */
  }

  const Ctx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext: typeof AudioContext })
      .webkitAudioContext;
  let ctx: AudioContext;
  try {
    ctx = new Ctx();
  } catch {
    // Fallback : play + simu
    try {
      await audio.play();
      simulateSpeech("………");
      await new Promise<void>((r) => {
        audio.onended = () => r();
        audio.onerror = () => r();
      });
    } catch {
      /* ignore */
    }
    return;
  }

  if (ctx.state === "suspended") {
    try {
      await ctx.resume();
    } catch {
      /* ignore */
    }
  }

  let analyser: AnalyserNode;
  let data: TimeDomain;
  try {
    const source = ctx.createMediaElementSource(audio);
    analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    analyser.smoothingTimeConstant = 0.6;
    source.connect(analyser);
    analyser.connect(ctx.destination);
    data = timeDomain(analyser.fftSize);
  } catch {
    // createMediaElementSource déjà lié ailleurs, etc.
    void ctx.close().catch(() => {});
    try {
      await audio.play();
      simulateSpeech("………");
      await new Promise<void>((r) => {
        audio.onended = () => r();
        audio.onerror = () => r();
      });
    } catch {
      /* ignore */
    }
    return;
  }

  tap = { audio, ctx, analyser, data };
  speaking = true;
  speechLevel = 0;
  emitStart();

  await new Promise<void>((resolve) => {
    const done = () => {
      clearTap();
      resolve();
    };
    audio.onended = done;
    audio.onerror = done;
    void audio.play().catch(done);
  });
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
    await playUrlWithLipSync(String(data.audio_url));
  } else {
    simulateSpeech(trimmed);
  }
}

/** Chime puis TTS — pour alertes perception externe. */
export async function speakAlert(text: string): Promise<void> {
  await playAttentionChime();
  await speakText(text);
}
