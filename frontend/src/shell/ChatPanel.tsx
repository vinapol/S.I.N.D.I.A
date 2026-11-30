import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type MouseEvent,
} from "react";
import { createPortal } from "react-dom";
import type { SessionSummary } from "../api/sessions";
import { isVoiceOn, setVoiceOn } from "../api/voice";
import type { Msg } from "../types/chat";
import { MessageBubble } from "../components/MessageBubble/MessageBubble";
import { AttachChip } from "../components/AttachChip/AttachChip";
import { useWakeWord } from "../hooks/useWakeWord";
import { formatDateFr } from "../lib/dates";
import { AvatarViewport } from "../components/AvatarViewport/AvatarViewport";
import { ConvPopover } from "./ConvPopover";
import { SysPopover } from "./SysPopover";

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
  onSubmit: (e: FormEvent) => void;
  /** Envoi direct (réveil vocal « SINDIA » + consigne). */
  onVoiceCommand?: (text: string) => void;
  onOpenMailWorkspace?: (artifactId: string) => void;
  onSelectSession: (id: string) => void;
  onNewChat: () => void | Promise<void>;
  onDeleteSession: (id: string, e: MouseEvent) => void;
  onRenameSession: (id: string, title: string) => void | Promise<void>;
  onLogout?: () => void;
  /** Scope historique courant (hors projet / nom projet). */
  scopeLabel?: string;
  /** Racine du projet code actif (chemins d’écriture). */
  projectRoot?: string | null;
};

export function ChatPanel(p: Props) {
  const [sysOpen, setSysOpen] = useState(false);
  const [convOpen, setConvOpen] = useState(false);
  const [voice, setVoice] = useState(isVoiceOn());
  const [headerSolid, setHeaderSolid] = useState(false);
  const [inputExpanded, setInputExpanded] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const messagesRef = useRef<HTMLDivElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);
  const expandTaRef = useRef<HTMLTextAreaElement>(null);
  const longInput = isLongInput(p.input);
  const voiceCmdRef = useRef(p.onVoiceCommand);
  voiceCmdRef.current = p.onVoiceCommand;

  const wake = useWakeWord({
    paused: p.loading,
    onCommand: (text) => {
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

  const canSend = Boolean(p.input.trim() || p.pendingFile);
  const anyOverlay = sysOpen || convOpen;
  const formRef = useRef<HTMLFormElement>(null);

  const attachFields = (
    <>
      <input
        ref={fileRef}
        type="file"
        className="file-input"
        accept=".txt,.md,.pdf,.csv,.json,.py,text/*,image/*"
        disabled={p.loading}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) p.setPendingFile(f);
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
    </>
  );

  return (
    <section className="panel chat" aria-label="Chat">
      <div className="chat-stage">
        <div className="chat-avatar-screen" aria-label="Avatar SINDIA">
          <div className="chat-avatar-box">
            <AvatarViewport busy={p.loading} />
          </div>
        </div>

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
              wake.enabled && wake.phase !== "off" ? " on" : ""
            }${wake.phase === "armed" ? " armed" : ""}${
              wake.phase === "denied" || wake.phase === "unsupported"
                ? " bad"
                : ""
            }`}
            role="switch"
            aria-checked={wake.enabled}
            aria-label={
              wake.phase === "armed"
                ? "À l'écoute de ta consigne"
                : wake.enabled
                  ? "Écoute du mot SINDIA activée"
                  : "Écoute coupée"
            }
            title={
              wake.phase === "unsupported"
                ? "Web Speech indisponible (Chrome/Edge recommandé)"
                : wake.phase === "denied"
                  ? "Micro refusé — recliquer pour autoriser"
                  : wake.phase === "armed"
                    ? `À toi… ${wake.interim || ""}`
                    : wake.enabled
                      ? "Dis « SINDIA » puis ta consigne"
                      : "Activer l'écoute wake-word"
            }
            onClick={() => wake.setArmed(!wake.enabled)}
          >
            <span className="voice-chip-dot" aria-hidden="true" />
            <span className="voice-chip-label">
              {wake.phase === "armed"
                ? "À TOI"
                : wake.phase === "denied"
                  ? "MICRO"
                  : wake.enabled
                    ? "ÉCOUTE"
                    : "MUTE"}
            </span>
          </button>
        </div>
        {wake.phase === "armed" && wake.interim ? (
          <p className="listen-interim" aria-live="polite">
            {wake.interim}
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
