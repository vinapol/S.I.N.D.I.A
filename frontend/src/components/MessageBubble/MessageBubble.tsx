import {
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { writeLocalFile } from "../../api/files";
import { sendMailDraft } from "../../api/mail";
import type { Msg } from "../../types/chat";
import "./MessageBubble.css";

type MailExchange = { userText: string; reply: string };

type Props = {
  msg: Msg;
  pending?: boolean;
  onMailExchange?: (ex: MailExchange) => void;
};

type Part =
  | { kind: "text"; text: string }
  | { kind: "fence"; lang: string; body: string };

/** Langages traités comme éditeur de code (chemin + Écrire). */
const CODE_LANGS = new Set([
  "python",
  "py",
  "typescript",
  "ts",
  "javascript",
  "js",
  "tsx",
  "jsx",
  "rust",
  "go",
  "java",
  "c",
  "cpp",
  "csharp",
  "cs",
  "php",
  "ruby",
  "sql",
  "bash",
  "sh",
  "shell",
  "zsh",
  "powershell",
  "kotlin",
  "swift",
  "scala",
  "r",
  "lua",
  "perl",
  "code",
  "snippet",
  "html",
  "css",
  "scss",
  "json",
  "yaml",
  "yml",
  "toml",
  "xml",
]);

/** Libellés affichés pour les fenêtres document. */
const DOC_LABELS: Record<string, string> = {
  mail: "brouillon",
  plan: "plan",
  simulation: "simulation",
  prospect: "prospection",
  agenda: "agenda",
  list: "liste",
  text: "texte",
  doc: "document",
  md: "markdown",
  markdown: "markdown",
  plain: "texte",
  output: "sortie",
};

function isCodeLang(lang: string): boolean {
  return CODE_LANGS.has(lang.toLowerCase());
}

function docLabel(lang: string): string {
  const key = lang.toLowerCase() || "texte";
  return DOC_LABELS[key] || key;
}

/** Découpe le message en texte + blocs ```lang ... ```. */
function splitCodeFences(raw: string): Part[] {
  const parts: Part[] = [];
  const re = /```([a-zA-Z0-9_+-]*)\s*\n?([\s\S]*?)```/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(raw)) !== null) {
    if (m.index > last) {
      parts.push({ kind: "text", text: raw.slice(last, m.index) });
    }
    parts.push({
      kind: "fence",
      lang: (m[1] || "text").toLowerCase(),
      body: m[2].replace(/\n$/, ""),
    });
    last = m.index + m[0].length;
  }
  if (last < raw.length) {
    parts.push({ kind: "text", text: raw.slice(last) });
  }
  return parts.length > 0 ? parts : [{ kind: "text", text: raw }];
}

/**
 * Texte « document » (non dialogue) : multi-lignes structurées,
 * listes, champs labellisés, titres métier, etc.
 */
function isDocumentText(text: string): boolean {
  const t = text.trim();
  if (!t) return false;
  const lines = t.split(/\n/).filter((l) => l.trim().length > 0);
  if (lines.length <= 1 && t.length < 160) return false;

  const structured =
    /^(À\s*:|Objet\s*:|Objectif\s*:|Hypothèse\s*:|Plan proposé|Brouillon|Simulation|Snippet|Prospection|Fichier suggéré)/im.test(
      t,
    ) ||
    /^\s*(\d+\.|[-•*])\s+\S/m.test(t) ||
    (lines.length >= 3 && /:\s*\S/.test(t));

  if (structured) return true;
  // Long texte multi-ligne hors petite réplique orale
  return lines.length >= 4 || (lines.length >= 2 && t.length >= 220);
}

function suggestPath(msgText: string, lang: string): string {
  const m = msgText.match(/Fichier suggéré\s*:\s*`([^`]+)`/i);
  if (m) return m[1];
  const ext =
    lang.startsWith("py")
      ? "py"
      : lang === "typescript" || lang === "ts"
        ? "ts"
        : lang === "javascript" || lang === "js"
          ? "js"
          : lang === "tsx"
            ? "tsx"
            : lang === "code" || lang === "snippet"
              ? "txt"
              : lang || "txt";
  return `snippets/sindia.${ext}`;
}

function ArtifactChrome({
  label,
  actions,
  children,
  status,
}: {
  label: string;
  actions?: ReactNode;
  children: ReactNode;
  status?: string;
}) {
  return (
    <div className="bubble-code">
      <div className="bubble-code-bar">
        <span className="bubble-code-dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <span className="bubble-code-lang">{label}</span>
        {actions ? <span className="bubble-code-actions">{actions}</span> : null}
      </div>
      {status ? (
        <div className="bubble-code-path">
          <span className="bubble-code-status">{status}</span>
        </div>
      ) : null}
      {children}
    </div>
  );
}

function DocPanel({
  lang,
  body: initial,
  onMailExchange,
}: {
  lang: string;
  body: string;
  onMailExchange?: (ex: MailExchange) => void;
}) {
  const editable = lang.toLowerCase() === "mail";
  const [text, setText] = useState(initial);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const label = docLabel(lang);

  useLayoutEffect(() => {
    if (!editable) return;
    const el = areaRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${el.scrollHeight}px`;
  }, [editable, text]);

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(text);
      setStatus("Copié");
    } catch {
      setStatus("Copie impossible");
    }
  }

  async function onSend() {
    if (busy || sent) return;
    setBusy(true);
    setStatus("Envoi…");
    try {
      const res = await sendMailDraft(text);
      const reply = res.reply || res.error || "Envoi terminé.";
      setStatus(res.ok ? "Envoyé" : res.error || "Échec");
      if (res.ok) setSent(true);
      onMailExchange?.({ userText: "Envoyer", reply });
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "Échec envoi");
    } finally {
      setBusy(false);
    }
  }

  return (
    <ArtifactChrome
      label={label}
      status={status || undefined}
      actions={
        <>
          <button type="button" className="bubble-code-btn" onClick={() => void onCopy()}>
            Copier
          </button>
          {editable ? (
            <button
              type="button"
              className="bubble-code-btn bubble-code-btn-send"
              disabled={busy || sent}
              onClick={() => void onSend()}
            >
              {sent ? "Envoyé" : "Envoyer"}
            </button>
          ) : null}
        </>
      }
    >
      {editable ? (
        <textarea
          ref={areaRef}
          className="bubble-code-edit bubble-doc-edit bubble-doc-mail"
          value={text}
          onChange={(e) => setText(e.target.value)}
          spellCheck
          rows={1}
          readOnly={sent}
        />
      ) : (
        <pre className="bubble-code-edit bubble-doc-edit bubble-doc-readonly">{text}</pre>
      )}
    </ArtifactChrome>
  );
}

function CodeBlock({
  lang,
  code: initial,
  defaultPath,
}: {
  lang: string;
  code: string;
  defaultPath: string;
}) {
  const [code, setCode] = useState(initial);
  const [path, setPath] = useState(defaultPath);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const label = lang === "code" || lang === "snippet" ? "snippet" : lang;

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(code);
      setStatus("Copié");
    } catch {
      setStatus("Copie impossible");
    }
  }

  async function onWrite() {
    const p = path.trim();
    if (!p) {
      setStatus("Chemin requis");
      return;
    }
    setBusy(true);
    try {
      const res = await writeLocalFile(p, code);
      setStatus(res.ok ? `Écrit : ${res.path}` : res.error || "échec");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "échec écriture");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="bubble-code">
      <div className="bubble-code-bar">
        <span className="bubble-code-dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <span className="bubble-code-lang">{label}</span>
        <span className="bubble-code-actions">
          <button type="button" className="bubble-code-btn" onClick={() => void onCopy()}>
            Copier
          </button>
          <button
            type="button"
            className="bubble-code-btn"
            disabled={busy}
            onClick={() => void onWrite()}
          >
            Écrire
          </button>
        </span>
      </div>
      <div className="bubble-code-path">
        <label htmlFor={`code-path-${label}-${defaultPath}`}>
          chemin
          <input
            id={`code-path-${label}-${defaultPath}`}
            value={path}
            onChange={(e) => setPath(e.target.value)}
            spellCheck={false}
          />
        </label>
        {status ? <span className="bubble-code-status">{status}</span> : null}
      </div>
      <textarea
        className="bubble-code-edit"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        spellCheck={false}
        rows={Math.min(24, Math.max(4, code.split("\n").length + 1))}
      />
    </div>
  );
}

function renderTextPart(
  text: string,
  key: number,
  asDocument: boolean,
  onMailExchange?: (ex: MailExchange) => void,
): ReactNode {
  const trimmed = text.replace(/^\n+|\n+$/g, "");
  if (!trimmed.trim()) return null;
  if (asDocument && isDocumentText(trimmed)) {
    return (
      <DocPanel
        key={key}
        lang="text"
        body={trimmed.trim()}
        onMailExchange={onMailExchange}
      />
    );
  }
  return (
    <pre key={key} className="bubble-text">
      {trimmed}
    </pre>
  );
}

export function MessageBubble({ msg, pending, onMailExchange }: Props) {
  const parts = useMemo(() => splitCodeFences(msg.text), [msg.text]);
  const hasFence = parts.some((p) => p.kind === "fence");
  const promoteDocs = msg.role === "assistant";
  const wholeDoc = !hasFence && promoteDocs && isDocumentText(msg.text);
  const hasPanel = hasFence || wholeDoc;

  const cls = ["bubble", msg.role, pending ? "pending" : "", hasPanel ? "has-panel" : ""]
    .filter(Boolean)
    .join(" ");

  let body: ReactNode;
  if (!hasFence) {
    if (wholeDoc) {
      body = (
        <div className="bubble-rich">
          <DocPanel
            lang="text"
            body={msg.text.trim()}
            onMailExchange={onMailExchange}
          />
        </div>
      );
    } else {
      body = <pre className="bubble-text">{msg.text}</pre>;
    }
  } else {
    body = (
      <div className="bubble-rich">
        {parts.map((p, i) => {
          if (p.kind === "text") {
            return renderTextPart(p.text, i, promoteDocs, onMailExchange);
          }
          if (isCodeLang(p.lang)) {
            return (
              <CodeBlock
                key={i}
                lang={p.lang}
                code={p.body}
                defaultPath={suggestPath(msg.text, p.lang)}
              />
            );
          }
          return (
            <DocPanel
              key={i}
              lang={p.lang || "text"}
              body={p.body}
              onMailExchange={onMailExchange}
            />
          );
        })}
      </div>
    );
  }

  return <article className={cls}>{body}</article>;
}
