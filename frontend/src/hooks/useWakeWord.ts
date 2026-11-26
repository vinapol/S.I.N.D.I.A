import { useCallback, useEffect, useRef, useState } from "react";
import { isListenOn, setListenOn } from "../api/listen";

export type WakePhase = "off" | "idle" | "armed" | "denied" | "unsupported";

type SpeechRec = SpeechRecognition;

type Opts = {
  /** true pendant envoi chat / TTS → on coupe le micro pour éviter la boucle. */
  paused?: boolean;
  onCommand: (text: string) => void;
};

/** Variantes FR / ASR navigateur pour « SINDIA ». */
const WAKE_RE =
  /\b(s\.?\s*i\.?\s*n\.?\s*d\.?\s*i\.?\s*a\.?|sindia|cindy|cynthia|syndia|cindia|sendia|synthia)\b/gi;

function getSpeechRecognitionCtor(): (new () => SpeechRec) | null {
  const w = window as unknown as {
    SpeechRecognition?: new () => SpeechRec;
    webkitSpeechRecognition?: new () => SpeechRec;
  };
  return w.SpeechRecognition || w.webkitSpeechRecognition || null;
}

function stripWake(text: string): string {
  return text.replace(WAKE_RE, " ").replace(/\s+/g, " ").trim();
}

function hasWake(text: string): boolean {
  WAKE_RE.lastIndex = 0;
  return WAKE_RE.test(text);
}

/**
 * Écoute continue : réveil sur « SINDIA », puis capture de la consigne
 * jusqu'à silence. Transcription via Web Speech (navigateur) — Whisper
 * backend n'est pas encore câblé sans WHISPER_BASE_URL / CLI.
 */
export function useWakeWord({ paused = false, onCommand }: Opts) {
  const [enabled, setEnabled] = useState(isListenOn);
  const [phase, setPhase] = useState<WakePhase>("off");
  const [interim, setInterim] = useState("");

  const onCommandRef = useRef(onCommand);
  onCommandRef.current = onCommand;
  const pausedRef = useRef(paused);
  pausedRef.current = paused;
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;

  const recRef = useRef<SpeechRec | null>(null);
  const armedRef = useRef(false);
  const bufferRef = useRef("");
  const silenceTimerRef = useRef<number | null>(null);
  const restartTimerRef = useRef<number | null>(null);
  const startingRef = useRef(false);

  const clearSilence = useCallback(() => {
    if (silenceTimerRef.current != null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
  }, []);

  const flushCommand = useCallback(() => {
    clearSilence();
    const raw = bufferRef.current.trim();
    bufferRef.current = "";
    armedRef.current = false;
    setInterim("");
    setPhase(enabledRef.current && !pausedRef.current ? "idle" : "off");
    const cmd = stripWake(raw);
    if (cmd.length >= 2) {
      onCommandRef.current(cmd);
    }
  }, [clearSilence]);

  const scheduleFlush = useCallback(() => {
    clearSilence();
    silenceTimerRef.current = window.setTimeout(() => {
      flushCommand();
    }, 1400);
  }, [clearSilence, flushCommand]);

  const stopRec = useCallback(() => {
    clearSilence();
    const rec = recRef.current;
    recRef.current = null;
    if (rec) {
      try {
        rec.onresult = null;
        rec.onerror = null;
        rec.onend = null;
        rec.stop();
      } catch {
        try {
          rec.abort();
        } catch {
          /* ignore */
        }
      }
    }
  }, [clearSilence]);

  const startRec = useCallback(() => {
    if (!enabledRef.current || pausedRef.current) return;
    if (startingRef.current || recRef.current) return;
    const Ctor = getSpeechRecognitionCtor();
    if (!Ctor) {
      setPhase("unsupported");
      return;
    }
    startingRef.current = true;
    const rec = new Ctor();
    rec.lang = "fr-FR";
    rec.continuous = true;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    rec.onresult = (ev: SpeechRecognitionEvent) => {
      if (pausedRef.current) return;
      let finals = "";
      let inter = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const r = ev.results[i];
        const piece = (r[0]?.transcript || "").trim();
        if (!piece) continue;
        if (r.isFinal) finals += (finals ? " " : "") + piece;
        else inter += (inter ? " " : "") + piece;
      }
      if (inter) setInterim(inter);

      const chunk = finals || inter;
      if (!chunk) return;

      if (!armedRef.current) {
        if (!hasWake(chunk) && !hasWake(`${bufferRef.current} ${chunk}`)) {
          return;
        }
        armedRef.current = true;
        setPhase("armed");
        // Garde ce qui suit le wake dans le même chunk
        const after = stripWake(chunk);
        bufferRef.current = after;
        setInterim(after || "…");
        if (finals) scheduleFlush();
        return;
      }

      if (finals) {
        bufferRef.current = `${bufferRef.current} ${finals}`.trim();
        setInterim(bufferRef.current);
        scheduleFlush();
      } else if (inter) {
        setInterim(`${bufferRef.current} ${inter}`.trim());
        scheduleFlush();
      }
    };

    rec.onerror = (ev: SpeechRecognitionErrorEvent) => {
      const err = ev.error || "";
      if (err === "not-allowed" || err === "service-not-allowed") {
        setPhase("denied");
        setListenOn(false);
        setEnabled(false);
        enabledRef.current = false;
        stopRec();
        return;
      }
      // aborted / no-speech : on relance via onend
    };

    rec.onend = () => {
      startingRef.current = false;
      recRef.current = null;
      if (!enabledRef.current || pausedRef.current) {
        if (!armedRef.current) setPhase(enabledRef.current ? "idle" : "off");
        return;
      }
      if (restartTimerRef.current != null) {
        window.clearTimeout(restartTimerRef.current);
      }
      restartTimerRef.current = window.setTimeout(() => {
        startRec();
      }, 280);
    };

    try {
      rec.start();
      recRef.current = rec;
      setPhase(armedRef.current ? "armed" : "idle");
    } catch {
      setPhase("denied");
    } finally {
      startingRef.current = false;
    }
  }, [scheduleFlush, stopRec]);

  const setArmed = useCallback(
    (on: boolean) => {
      setListenOn(on);
      setEnabled(on);
      enabledRef.current = on;
      if (!on) {
        armedRef.current = false;
        bufferRef.current = "";
        setInterim("");
        stopRec();
        setPhase("off");
        return;
      }
      stopRec();
      window.setTimeout(() => startRec(), 50);
    },
    [startRec, stopRec],
  );

  useEffect(() => {
    function sync(e: Event) {
      const on = Boolean((e as CustomEvent).detail);
      setEnabled(on);
      enabledRef.current = on;
      if (!on) {
        stopRec();
        setPhase("off");
      } else if (!pausedRef.current) {
        startRec();
      }
    }
    window.addEventListener("sindia-listen", sync);
    return () => window.removeEventListener("sindia-listen", sync);
  }, [startRec, stopRec]);

  useEffect(() => {
    if (!enabled) {
      stopRec();
      setPhase("off");
      return;
    }
    if (paused) {
      // Si on coupe pendant une prise, on jette le buffer (évite double envoi)
      clearSilence();
      stopRec();
      armedRef.current = false;
      bufferRef.current = "";
      setInterim("");
      setPhase("idle");
      return;
    }
    startRec();
    return () => {
      if (restartTimerRef.current != null) {
        window.clearTimeout(restartTimerRef.current);
      }
      stopRec();
    };
  }, [enabled, paused, startRec, stopRec, clearSilence]);

  return {
    enabled,
    phase,
    interim,
    setArmed,
    supported: Boolean(getSpeechRecognitionCtor()),
  };
}
