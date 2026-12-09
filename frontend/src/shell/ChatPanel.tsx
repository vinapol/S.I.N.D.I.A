import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { createPortal } from "react-dom";
import type { SessionSummary } from "../api/sessions";
import { isVoiceOn, setVoiceOn } from "../api/voice";
import { transcribeAudio } from "../api/stt";
import type { Msg } from "../types/chat";
import { MessageBubble } from "../components/MessageBubble/MessageBubble";
import { AttachChip } from "../components/AttachChip/AttachChip";
import { useWakeWord } from "../hooks/useWakeWord";
import { formatDateFr } from "../lib/dates";
import { AvatarViewport } from "../components/AvatarViewport/AvatarViewport";
import { PlansBanner } from "../components/PlansBanner/PlansBanner";
import { ConvPopover } from "./ConvPopover";
import { SysPopover } from "./SysPopover";

const AVATAR_FLOAT_KEY = "sindia.avatar.float.v2";

type AvatarFloatState = {
  on: boolean;
  x: number;
  y: number;
  w: number;
  h: number;
};

/** Format portrait vertical (≈ 9:16), type téléphone — skin plus grand. */
function verticalAvatarSize(): { w: number; h: number } {
  const w = Math.min(360, Math.max(280, Math.round(window.innerWidth * 0.26)));
  const h = Math.min(
    window.innerHeight - 48,
    Math.max(500, Math.round(w * (16 / 9))),
  );
  return { w, h };
}

function defaultAvatarFloat(): AvatarFloatState {
  const { w, h } = verticalAvatarSize();
  return {
    on: false,
    x: Math.max(16, window.innerWidth - w - 28),
    y: 28,
    w,
    h,
  };
}

function loadAvatarFloat(): AvatarFloatState {
  try {
    const raw = localStorage.getItem(AVATAR_FLOAT_KEY);
    if (!raw) return defaultAvatarFloat();
    const p = JSON.parse(raw) as Partial<AvatarFloatState>;
    const base = defaultAvatarFloat();
    const portrait = verticalAvatarSize();
    // Forcer le format vertical même si une ancienne taille paysage était sauvée
    const w =
      typeof p.w === "number" && p.h && p.w < p.h ? p.w : portrait.w;
    const h =
      typeof p.h === "number" && p.w && p.h > p.w ? p.h : portrait.h;
    return {
      on: Boolean(p.on),
      x: typeof p.x === "number" ? p.x : base.x,
      y: typeof p.y === "number" ? p.y : base.y,
      w,
      h,
    };
  } catch {
    return defaultAvatarFloat();
  }
}

function saveAvatarFloat(state: AvatarFloatState) {
  try {
    localStorage.setItem(AVATAR_FLOAT_KEY, JSON.stringify(state));
  } catch {
    /* ignore */
  }
}

const LONG_CHARS = 280;
const LONG_LINES = 5;

function isLongInput(text: string): boolean {
  return text.length >= LONG_CHARS || text.split("\n").length >= LONG_LINES;
}

type Props = {
  sessionId: string;
  sessions: SessionSummary[];
  messages: Msg[];
  loading: boolean;
  input: string;
  setInput: (v: string) => void;
  pendingFile: File | null;
  setPendingFile: (f: File | null) => void;
  pendingDoc?: { id: string; title?: string; filename: string } | null;
  setPendingDoc?: (
    d: { id: string; title?: string; filename: string } | null,
  ) => void;
  tokenToday?: number;
  tokenLast?: number;
  onSubmit: (e: FormEvent) => void;
  /** Envoi texte (bypass form submit). */
  onSendText?: (text: string) => void | Promise<void>;
  /** Envoi direct (réveil vocal « SINDIA » + consigne). */
  onVoiceCommand?: (text: string) => void;
  onOpenMailWorkspace?: (artifactId: string) => void;
  onDocumentsChanged?: () => void;
  onSelectSession: (id: string) => void;
  onNewChat: () => void | Promise<void>;
  onDeleteSession: (id: string, e: MouseEvent) => void;
  onRenameSession: (id: string, title: string) => void | Promise<void>;
  onLogout?: () => void;
  /** Scope historique courant (hors projet / nom projet). */
  scopeLabel?: string;
  /** Racine du projet code actif (chemins d’écriture). */
  projectRoot?: string | null;
  /** Pastille Plan en cours → Suivi / Planification. */
  onOpenPlansPanel?: () => void;
};

export function ChatPanel(p: Props) {
  const [sysOpen, setSysOpen] = useState(false);
  const [convOpen, setConvOpen] = useState(false);
  const [voice, setVoice] = useState(isVoiceOn());
  const [headerSolid, setHeaderSolid] = useState(false);
  const [inputExpanded, setInputExpanded] = useState(false);
  const [avatarFloat, setAvatarFloat] = useState<AvatarFloatState>(loadAvatarFloat);
  const [dictating, setDictating] = useState(false);
  const [dictatBusy, setDictatBusy] = useState(false);
  const [dictatErr, setDictatErr] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const messagesRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const expandTaRef = useRef<HTMLTextAreaElement>(null);
  const avatarDockRef = useRef<HTMLDivElement>(null);
  const floatWinRef = useRef<HTMLDivElement>(null);
  const mediaRecRef = useRef<MediaRecorder | null>(null);
  const mediaChunksRef = useRef<Blob[]>([]);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const micClickTimerRef = useRef<number | null>(null);
  const dragRef = useRef<{
    ox: number;
    oy: number;
    sx: number;
    sy: number;
    startedDocked: boolean;
    undocked: boolean;
  } | null>(null);
  const resizeRef = useRef<{
    ox: number;
    oy: number;
    sw: number;
    sh: number;
  } | null>(null);

  const clampFloatSize = useCallback((w: number, h: number) => {
    const maxW = Math.min(480, window.innerWidth - 24);
    const maxH = window.innerHeight - 24;
    let nw = Math.min(maxW, Math.max(240, w));
    let nh = Math.min(maxH, Math.max(400, h));
    // Garder un format vertical
    if (nh < nw * 1.15) nh = Math.min(maxH, Math.round(nw * (16 / 9)));
    return { w: Math.round(nw), h: Math.round(nh) };
  }, []);
  const longInput = isLongInput(p.input);
  const voiceCmdRef = useRef(p.onVoiceCommand);
  voiceCmdRef.current = p.onVoiceCommand;
  const sendTextRef = useRef(p.onSendText);
  sendTextRef.current = p.onSendText;

  const stopMediaTracks = useCallback(() => {
    mediaStreamRef.current?.getTracks().forEach((t) => t.stop());
    mediaStreamRef.current = null;
  }, []);

  const inputRef = useRef(p.input);
  inputRef.current = p.input;
  const setInputRef = useRef(p.setInput);
  setInputRef.current = p.setInput;

  const finishDictation = useCallback(async (blob: Blob) => {
    setDictatBusy(true);
    setDictatErr(null);
    try {
      const res = await transcribeAudio(blob, { language: "fr" });
      if (!res.ok || !res.text) {
        setDictatErr(res.error || "Transcription vide");
        return;
      }
      const piece = res.text.trim();
      const cur = inputRef.current.trim();
      setInputRef.current(cur ? `${cur} ${piece}` : piece);
    } catch (e) {
      setDictatErr(e instanceof Error ? e.message : "Échec STT");
    } finally {
      setDictatBusy(false);
    }
  }, []);

  const toggleDictation = useCallback(async () => {
    if (dictatBusy) return;
    if (dictating && mediaRecRef.current) {
      mediaRecRef.current.stop();
      setDictating(false);
      return;
    }
    setDictatErr(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
      mediaChunksRef.current = [];
      const mime = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "";
      const rec = mime
        ? new MediaRecorder(stream, { mimeType: mime })
        : new MediaRecorder(stream);
      mediaRecRef.current = rec;
      rec.ondataavailable = (ev) => {
        if (ev.data.size > 0) mediaChunksRef.current.push(ev.data);
      };
      rec.onstop = () => {
        const blob = new Blob(mediaChunksRef.current, {
          type: rec.mimeType || "audio/webm",
        });
        mediaChunksRef.current = [];
        mediaRecRef.current = null;
        stopMediaTracks();
        void finishDictation(blob);
      };
      rec.start();
      setDictating(true);
    } catch (e) {
      stopMediaTracks();
      setDictating(false);
      setDictatErr(
        e instanceof Error ? e.message : "Micro indisponible",
      );
    }
  }, [dictating, dictatBusy, finishDictation, stopMediaTracks]);

  useEffect(() => {
    return () => {
      if (micClickTimerRef.current != null) {
        window.clearTimeout(micClickTimerRef.current);
      }
      try {
        mediaRecRef.current?.stop();
      } catch {
        /* ignore */
      }
      stopMediaTracks();
    };
  }, [stopMediaTracks]);

  const patchAvatarFloat = useCallback(
    (mut: (s: AvatarFloatState) => AvatarFloatState) => {
      setAvatarFloat((prev) => {
        const next = mut(prev);
        saveAvatarFloat(next);
        return next;
      });
    },
    [],
  );

  function onAvatarHandlePointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    const rect =
      (avatarFloat.on
        ? e.currentTarget.closest(".chat-avatar-float")
        : avatarDockRef.current
      )?.getBoundingClientRect() ?? null;
    dragRef.current = {
      ox: e.clientX,
      oy: e.clientY,
      sx: avatarFloat.on ? avatarFloat.x : rect?.left ?? e.clientX,
      sy: avatarFloat.on ? avatarFloat.y : rect?.top ?? e.clientY,
      startedDocked: !avatarFloat.on,
      undocked: avatarFloat.on,
    };
  }

  function onAvatarHandlePointerMove(e: ReactPointerEvent<HTMLDivElement>) {
    const d = dragRef.current;
    if (!d) return;
    const dx = e.clientX - d.ox;
    const dy = e.clientY - d.oy;
    if (d.startedDocked && !d.undocked) {
      if (Math.hypot(dx, dy) < 14) return;
      d.undocked = true;
      const rect =
        avatarDockRef.current?.getBoundingClientRect() ??
        new DOMRect(e.clientX, e.clientY, 280, 500);
      const prev = avatarFloat;
      const sized =
        prev.w > 0 && prev.h > prev.w
          ? clampFloatSize(prev.w, prev.h)
          : verticalAvatarSize();
      patchAvatarFloat(() => ({
        on: true,
        x: Math.max(8, rect.left + dx),
        y: Math.max(8, rect.top + dy),
        w: sized.w,
        h: sized.h,
      }));
      return;
    }
    if (!d.undocked) return;
    const maxX = window.innerWidth - 100;
    const maxY = window.innerHeight - 80;
    patchAvatarFloat((s) => ({
      ...s,
      on: true,
      x: Math.min(maxX, Math.max(8, d.sx + dx)),
      y: Math.min(maxY, Math.max(8, d.sy + dy)),
    }));
  }

  function onAvatarHandlePointerUp(e: ReactPointerEvent<HTMLDivElement>) {
    const d = dragRef.current;
    dragRef.current = null;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
    if (!d) return;
    // Relâche dans la colonne chat (zone droite) → redock
    if (d.undocked && e.clientX > window.innerWidth * 0.55) {
      const chatCol = document.querySelector(".panel.chat");
      const r = chatCol?.getBoundingClientRect();
      if (r && e.clientX >= r.left - 8 && e.clientY >= r.top - 8) {
        patchAvatarFloat((s) => ({ ...s, on: false }));
      }
    }
  }

  function toggleAvatarFloat() {
    patchAvatarFloat((s) => {
      if (s.on) return { ...s, on: false };
      const rect = avatarDockRef.current?.getBoundingClientRect();
      const base = defaultAvatarFloat();
      const kept =
        s.w > 0 && s.h > s.w
          ? clampFloatSize(s.w, s.h)
          : verticalAvatarSize();
      return {
        on: true,
        x: rect ? Math.max(8, rect.right - kept.w) : base.x,
        y: rect ? Math.max(8, rect.top) : base.y,
        w: kept.w,
        h: kept.h,
      };
    });
  }

  function onResizePointerDown(e: ReactPointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    resizeRef.current = {
      ox: e.clientX,
      oy: e.clientY,
      sw: avatarFloat.w,
      sh: avatarFloat.h,
    };
  }

  function onResizePointerMove(e: ReactPointerEvent<HTMLDivElement>) {
    const r = resizeRef.current;
    if (!r) return;
    const dx = e.clientX - r.ox;
    const dy = e.clientY - r.oy;
    // Principalement la hauteur ; largeur suit le ratio portrait
    const nextH = r.sh + dy;
    const nextW = r.sw + dx;
    const sized = clampFloatSize(nextW, nextH);
    patchAvatarFloat((s) => ({
      ...s,
      w: sized.w,
      h: sized.h,
      x: Math.min(s.x, window.innerWidth - sized.w - 8),
      y: Math.min(s.y, window.innerHeight - sized.h - 8),
    }));
  }

  function onResizePointerUp(e: ReactPointerEvent<HTMLDivElement>) {
    resizeRef.current = null;
    try {
      e.currentTarget.releasePointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
  }

  const avatarInner = (
    <>
      <div
        className="chat-avatar-float-handle"
        role="button"
        tabIndex={0}
        aria-label={
          avatarFloat.on
            ? "Avatar SINDIA flottant — glisser pour déplacer"
            : "Glisser pour détacher l’avatar SINDIA"
        }
        title={
          avatarFloat.on
            ? "Glisser · double-clic ou Ancrer pour remettre dans le chat"
            : "Glisser pour détacher l’avatar (le chat prend toute la place)"
        }
        onPointerDown={onAvatarHandlePointerDown}
        onPointerMove={onAvatarHandlePointerMove}
        onPointerUp={onAvatarHandlePointerUp}
        onPointerCancel={onAvatarHandlePointerUp}
        onDoubleClick={toggleAvatarFloat}
      >
        <span className="chat-float-handle-grip" aria-hidden="true" />
        <span className="chat-float-handle-label">
          {avatarFloat.on ? "SINDIA · flottant" : "SINDIA"}
        </span>
        <button
          type="button"
          className="chat-float-toggle"
          aria-label={avatarFloat.on ? "Ancrer l’avatar" : "Détacher l’avatar"}
          onClick={(ev) => {
            ev.stopPropagation();
            toggleAvatarFloat();
          }}
          onPointerDown={(ev) => ev.stopPropagation()}
        >
          {avatarFloat.on ? "Ancrer" : "Détacher"}
        </button>
      </div>
      <div className="chat-avatar-box">
        <AvatarViewport busy={p.loading} />
      </div>
    </>
  );

  const wake = useWakeWord({
    paused: p.loading,
    onCommand: (text) => {
      if (sendTextRef.current) {
        void sendTextRef.current(text);
        return;
      }
      voiceCmdRef.current?.(text);
    },
  });

  const active = p.sessions.find((s) => s.id === p.sessionId);
  const threadTitle =
    active?.title ||
    active?.preview ||
    (p.messages[0]?.text.slice(0, 48) || "Discussion");
  const threadMeta = [
    p.scopeLabel,
    active
      ? formatDateFr(active.updated_at || active.created_at)
      : "Historique & nouvelle conversation",
  ]
    .filter(Boolean)
    .join(" · ");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    const el = messagesRef.current;
    if (!el) return;
    const id = window.setTimeout(() => {
      setHeaderSolid((el.scrollTop || 0) > 8);
    }, 80);
    return () => window.clearTimeout(id);
  }, [p.messages, p.loading]);

  useEffect(() => {
    const el = messagesRef.current;
    if (!el) return;
    function syncSolid() {
      const top = el?.scrollTop || 0;
      setHeaderSolid(top > 8);
    }
    syncSolid();
    el.addEventListener("scroll", syncSolid, { passive: true });
    const ro = typeof ResizeObserver !== "undefined"
      ? new ResizeObserver(syncSolid)
      : null;
    ro?.observe(el);
    return () => {
      el.removeEventListener("scroll", syncSolid);
      ro?.disconnect();
    };
  }, [p.messages.length]);

  useEffect(() => {
    function sync(e: Event) {
      const detail = (e as CustomEvent<boolean>).detail;
      if (typeof detail === "boolean") setVoice(detail);
      else setVoice(isVoiceOn());
    }
    window.addEventListener("sindia-voice", sync);
    return () => window.removeEventListener("sindia-voice", sync);
  }, []);

  useEffect(() => {
    const el = taRef.current;
    if (!el) return;
    if (longInput) {
      el.style.height = "";
      return;
    }
    el.style.height = "0px";
    el.style.height = `${Math.min(120, Math.max(40, el.scrollHeight))}px`;
  }, [p.input, longInput]);

  useEffect(() => {
    if (!inputExpanded) return;
    expandTaRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setInputExpanded(false);
    }
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [inputExpanded]);

  function closeOverlays() {
    setSysOpen(false);
    setConvOpen(false);
  }

  function toggleSys() {
    setSysOpen((o) => {
      const next = !o;
      if (next) setConvOpen(false);
      return next;
    });
  }

  function toggleConv() {
    setConvOpen((o) => {
      const next = !o;
      if (next) setSysOpen(false);
      return next;
    });
  }

  const canSend = Boolean(p.input.trim() || p.pendingFile || p.pendingDoc);
  const anyOverlay = sysOpen || convOpen;
  const formRef = useRef<HTMLFormElement>(null);

  const attachFields = (
    <>
      <input
        ref={fileRef}
        type="file"
        className="file-input"
        accept=".txt,.md,.pdf,.csv,.tsv,.xlsx,.xlsm,.json,.py,text/*,image/*,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
        disabled={p.loading}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) {
            p.setPendingFile(f);
            p.setPendingDoc?.(null);
          }
        }}
      />
      <button
        type="button"
        className="btn-attach"
        disabled={p.loading}
        onClick={() => fileRef.current?.click()}
      >
        Fichier
      </button>
    </>
  );

  return (
    <section className="panel chat" aria-label="Chat">
      <div
        className={`chat-stage${avatarFloat.on ? " chat-stage--avatar-float" : ""}`}
      >
        {!avatarFloat.on ? (
          <div
            className="chat-avatar-screen"
            aria-label="Avatar SINDIA"
            ref={avatarDockRef}
          >
            {avatarInner}
          </div>
        ) : (
          createPortal(
            <div
              ref={floatWinRef}
              className="chat-avatar-float"
              style={{
                left: avatarFloat.x,
                top: avatarFloat.y,
                width: avatarFloat.w,
                height: avatarFloat.h,
              }}
              aria-label="Avatar SINDIA flottant"
            >
              {avatarInner}
              <div
                className="chat-avatar-float-resize"
                role="slider"
                aria-label="Redimensionner la fenêtre SINDIA"
                aria-valuemin={200}
                aria-valuemax={420}
                aria-valuenow={avatarFloat.w}
                title="Glisser pour redimensionner"
                onPointerDown={onResizePointerDown}
                onPointerMove={onResizePointerMove}
                onPointerUp={onResizePointerUp}
                onPointerCancel={onResizePointerUp}
              />
            </div>,
            document.body,
          )
        )}

        <div className="chat-bubbles">
          <div className="float-controls">
            <button
              type="button"
              className={`fab orb od-touch${p.loading ? " busy" : ""}`}
              data-busy={p.loading ? "true" : "false"}
              aria-label="Ouvrir le menu Systèmes"
              aria-expanded={sysOpen}
              aria-controls="sys-panel"
              onClick={toggleSys}
            >
              <svg
                className="orb-glyph"
                width="22"
                height="22"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.75"
                aria-hidden="true"
              >
                <path d="M4 7h16M4 12h16M4 17h16" />
              </svg>
              <span className="orb-ring" aria-hidden="true" />
            </button>
            <button
              type="button"
              className="fab od-touch"
              aria-label="Ouvrir les conversations"
              aria-expanded={convOpen}
              aria-controls="conv-panel"
              onClick={toggleConv}
            >
              <svg
                width="20"
                height="20"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.75"
                aria-hidden="true"
              >
                <path d="M5 6.5A2.5 2.5 0 0 1 7.5 4h9A2.5 2.5 0 0 1 19 6.5v7A2.5 2.5 0 0 1 16.5 16H10l-4.2 3.2c-.5.4-1.3 0-1.3-.6V6.5Z" />
              </svg>
            </button>
          </div>

          <div
            className={`chat-heading-float${headerSolid ? " is-solid" : ""}`}
          >
            <h1>{threadTitle}</h1>
            <p>{threadMeta}</p>
          </div>

          {anyOverlay ? (
            <div className="scrim" onClick={closeOverlays} aria-hidden="true" />
          ) : null}

          <SysPopover
            open={sysOpen}
            onClose={() => setSysOpen(false)}
            onLogout={p.onLogout}
          />
          <ConvPopover
            open={convOpen}
            sessions={p.sessions}
            sessionId={p.sessionId}
            onSelect={p.onSelectSession}
            onNew={() => void p.onNewChat()}
            onDelete={p.onDeleteSession}
            onRename={p.onRenameSession}
            onClose={() => setConvOpen(false)}
          />

          <div className="thread">
            <div
              className="messages no-scrollbar"
              aria-live="polite"
              ref={messagesRef}
            >
              {p.messages.map((msg) => (
                <div key={msg.id} className="bubble-wrap">
                  <span className={`role-label ${msg.role}`}>
                    {msg.role === "user" ? "Vous" : "S.I.N.D.I.A."}
                  </span>
                  <MessageBubble
                    msg={msg}
                    onOpenMailWorkspace={p.onOpenMailWorkspace}
                    projectRoot={p.projectRoot}
                    onDocumentsChanged={p.onDocumentsChanged}
                  />
                </div>
              ))}
              {p.loading ? (
                <div className="bubble-wrap" aria-busy="true">
                  <span className="role-label assistant">S.I.N.D.I.A.</span>
                  <MessageBubble
                    msg={{ id: "pending", role: "assistant", text: "" }}
                    pending
                  />
                </div>
              ) : null}
              <div ref={bottomRef} />
            </div>
          </div>
        </div>
      </div>

      <div className="composer-wrap">
        <PlansBanner onOpenPlansPanel={p.onOpenPlansPanel} />
        <div className="composer-chips">
          <button
            type="button"
            className={`voice-chip voice-chip-composer${voice ? " on" : ""}`}
            role="switch"
            aria-checked={voice}
            aria-label={voice ? "Voix activée" : "Voix coupée"}
            title={voice ? "Voix ON (Piper)" : "Voix OFF"}
            onClick={() => {
              const on = !voice;
              setVoice(on);
              setVoiceOn(on);
            }}
          >
            <span className="voice-chip-dot" aria-hidden="true" />
            <span className="voice-chip-label">
              VOIX {voice ? "ON" : "OFF"}
            </span>
          </button>
          <button
            type="button"
            className={`voice-chip voice-chip-composer listen-chip${
              dictating || dictatBusy || (wake.enabled && wake.phase !== "off")
                ? " on"
                : ""
            }${dictating || wake.phase === "armed" ? " armed" : ""}${
              dictatErr ||
              wake.phase === "denied" ||
              wake.phase === "unsupported"
                ? " bad"
                : ""
            }`}
            role="switch"
            aria-checked={wake.enabled || dictating}
            disabled={p.loading || dictatBusy}
            aria-label={
              dictating
                ? "Arrêter la dictée"
                : wake.phase === "armed"
                  ? "À l'écoute de ta consigne"
                  : wake.enabled
                    ? "Micro ON"
                    : "Micro OFF"
            }
            title={
              dictatErr
                ? dictatErr
                : dictating
                  ? "Clic = stop + Whisper → champ texte"
                  : wake.phase === "denied"
                    ? "Micro refusé — recliquer pour autoriser"
                    : wake.phase === "armed"
                      ? `À toi… ${wake.interim || ""}`
                      : "Clic = écoute SINDIA · Double-clic = dictée Whisper"
            }
            onClick={() => {
              if (dictatBusy) return;
              if (dictating) {
                void toggleDictation();
                return;
              }
              // Debounce : laisse passer un double-clic (dictée Whisper)
              if (micClickTimerRef.current != null) {
                window.clearTimeout(micClickTimerRef.current);
              }
              micClickTimerRef.current = window.setTimeout(() => {
                micClickTimerRef.current = null;
                wake.setArmed(!wake.enabled);
              }, 280);
            }}
            onDoubleClick={(e) => {
              e.preventDefault();
              if (micClickTimerRef.current != null) {
                window.clearTimeout(micClickTimerRef.current);
                micClickTimerRef.current = null;
              }
              if (dictatBusy || p.loading || dictating) return;
              if (wake.enabled) wake.setArmed(false);
              void toggleDictation();
            }}
          >
            <span className="voice-chip-dot" aria-hidden="true" />
            <span className="voice-chip-label">
              {dictatBusy
                ? "STT…"
                : dictating
                  ? "REC"
                  : wake.phase === "armed"
                    ? "À TOI"
                    : wake.phase === "denied"
                      ? "MICRO"
                      : wake.enabled
                        ? "MICRO"
                        : "MUTE"}
            </span>
          </button>
          {p.pendingFile ? (
            <AttachChip
              name={p.pendingFile.name}
              disabled={p.loading}
              onClear={() => {
                p.setPendingFile(null);
                if (fileRef.current) fileRef.current.value = "";
              }}
            />
          ) : null}
          {p.pendingDoc ? (
            <AttachChip
              name={p.pendingDoc.filename || p.pendingDoc.title || "document"}
              disabled={p.loading}
              onClear={() => p.setPendingDoc?.(null)}
            />
          ) : null}
          {typeof p.tokenToday === "number" ? (
            <span
              className="token-usage-chip"
              title={
                p.tokenLast
                  ? `Dernier appel API : +${p.tokenLast.toLocaleString("fr-FR")} tok · Mois (Scaleway) : ${p.tokenToday.toLocaleString("fr-FR")} tok`
                  : `Tokens API payants ce mois (Scaleway) : ${p.tokenToday.toLocaleString("fr-FR")}`
              }
              aria-label={`Tokens API payants ce mois ${p.tokenToday}`}
            >
              <span className="token-usage-label">
                {p.tokenToday.toLocaleString("fr-FR")} tok
                <span className="token-usage-delta"> / mois</span>
                {p.tokenLast ? (
                  <span className="token-usage-delta">
                    {" "}
                    · +{p.tokenLast.toLocaleString("fr-FR")}
                  </span>
                ) : null}
              </span>
            </span>
          ) : null}
        </div>
        {wake.phase === "armed" && wake.interim ? (
          <p className="listen-interim" aria-live="polite">
            {wake.interim}
          </p>
        ) : null}
        {dictatErr ? (
          <p className="listen-interim dictat-err" aria-live="polite">
            {dictatErr}
          </p>
        ) : null}
        <form
          ref={formRef}
          className={`composer${longInput ? " is-long" : ""}`}
          onSubmit={(e) => {
            if (!canSend || p.loading) {
              e.preventDefault();
              return;
            }
            if (p.onSendText) {
              e.preventDefault();
              void p.onSendText(p.input);
              return;
            }
            p.onSubmit(e);
          }}
        >
          {longInput ? (
            <div className="composer-long-card">
              <button
                type="button"
                className="composer-expand"
                title="Agrandir"
                aria-label="Agrandir le message"
                onClick={() => setInputExpanded(true)}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
                  <path d="M9 3H3v6M15 3h6v6M9 21H3v-6M21 15v6h-6" />
                  <path d="M3 3l7 7M21 3l-7 7M3 21l7-7M21 21l-7-7" />
                </svg>
              </button>
              <label className="sr-only" htmlFor="composer-input">
                Message
              </label>
              <textarea
                id="composer-input"
                ref={taRef}
                className="composer-input composer-input-long"
                rows={6}
                placeholder="Écrire à S.I.N.D.I.A.…"
                autoComplete="off"
                disabled={p.loading}
                value={p.input}
                onChange={(e) => p.setInput(e.target.value)}
              />
            </div>
          ) : null}

          {!longInput ? (
            <>
              <div className="composer-attach">{attachFields}</div>
              <label className="sr-only" htmlFor="composer-input">
                Message
              </label>
              <textarea
                id="composer-input"
                ref={taRef}
                className="composer-input"
                rows={1}
                placeholder="Écrire à S.I.N.D.I.A.…"
                autoComplete="off"
                disabled={p.loading}
                value={p.input}
                onChange={(e) => p.setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    if (!canSend || p.loading) return;
                    formRef.current?.requestSubmit();
                  }
                }}
              />
              <button
                type="submit"
                className="btn btn-primary"
                disabled={p.loading || !canSend}
              >
                Envoyer
              </button>
            </>
          ) : (
            <div className="composer-toolbar">
              <div className="composer-attach">{attachFields}</div>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={p.loading || !canSend}
              >
                Envoyer
              </button>
            </div>
          )}
        </form>
      </div>

      {inputExpanded
        ? createPortal(
            <div className="composer-expand-root" role="presentation">
              <button
                type="button"
                className="composer-expand-scrim"
                aria-label="Fermer"
                onClick={() => setInputExpanded(false)}
              />
              <div
                className="composer-expand-panel"
                role="dialog"
                aria-modal="true"
                aria-label="Éditer le message"
              >
                <header className="composer-expand-head">
                  <strong>Message</strong>
                  <button
                    type="button"
                    className="composer-expand-close"
                    onClick={() => setInputExpanded(false)}
                  >
                    Fermer
                  </button>
                </header>
                <textarea
                  ref={expandTaRef}
                  className="composer-expand-ta"
                  value={p.input}
                  disabled={p.loading}
                  onChange={(e) => p.setInput(e.target.value)}
                  placeholder="Écrire à S.I.N.D.I.A.…"
                />
                <footer className="composer-expand-foot">
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={p.loading || !canSend}
                    onClick={() => {
                      setInputExpanded(false);
                      if (!canSend || p.loading) return;
                      formRef.current?.requestSubmit();
                    }}
                  >
                    Envoyer
                  </button>
                </footer>
              </div>
            </div>,
            document.body,
          )
        : null}
    </section>
  );
}
