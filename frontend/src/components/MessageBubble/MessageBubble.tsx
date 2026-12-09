import {
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { writeLocalFile } from "../../api/files";
import type { Msg } from "../../types/chat";
import {
  HitlDocCard,
  parseHitlDocPayload,
} from "../HitlDocCard/HitlDocCard";
import {
  HitlPlanCard,
  parseHitlPlanPayload,
} from "../HitlPlanCard/HitlPlanCard";
import {
  artifactIdForFence,
  docLabel,
  isChatProseFence,
  isCodeLang,
  splitCodeFences,
} from "../../utils/fences";
import "./MessageBubble.css";

type Props = {
  msg: Msg;
  pending?: boolean;
  /** Ouvre le brouillon mail dans le Workspace (édition + envoi). */
  onOpenMailWorkspace?: (artifactId: string) => void;
  /** Racine projet code actif → chemins relatifs d’écriture. */
  projectRoot?: string | null;
  /** Refresh bibliothèque docs après approbation HITL. */
  onDocumentsChanged?: () => void;
};

/**
 * Texte « document » (non dialogue) : multi-lignes structurées,
 * listes, champs labellisés, titres métier, etc.
 * Le chitchat / prose orale reste une bulle (pas de panneau éditable).
 */
function isDocumentText(text: string): boolean {
  const t = text.trim();
  if (!t) return false;

  // Confirmations / dialogue oral → bulle texte, pas panneau « Créer le fichier »
  if (
    /^(C['’]est noté|Je le savais déjà|R[eè]gle enregistrée|Noté\b)/i.test(t)
  ) {
    return false;
  }
  // Analyse / brouillon réponse — panneau chat, pas artefact fichier
  if (/^—\s*Analyse\s*—/m.test(t) || /Brouillon réponse/i.test(t)) {
    return false;
  }
  // Statut journée / LinkedIn — dialogue opérationnel
  if (/Objectifs du jour|DAY_STATUS|LinkedIn bloque/i.test(t)) {
    return false;
  }
  // Offre / signature persona — corps de message, pas DocPanel
  if (/Je suis Jean-Sébastien|Cordialement,/i.test(t)) {
    return false;
  }
  // Réponses chat (analyse, refus, chitchat) — jamais un artefact fichier
  if (
    /^(Je suis S\.?I\.?N\.?D\.?I\.?A|Ouais[, ]|Oklahoma|Pour (?:l['’]instant|analyser)|Je (?:n['’]ai pas|peux|vais|ne (?:peux|peux pas)|connais|tiens|vois|retrouve)|J['’]ai\b|Voici\b|Dydu\b|Biolevate\b)/i.test(
      t,
    ) ||
    /\bassistant de traduction\b/i.test(t) ||
    /\bprofil LinkedIn\b/i.test(t)
  ) {
    return false;
  }
  // Prose conversationnelle (phrases, pas structure document)
  if (
    !/^(À\s*:|Objet\s*:|Objectif\s*:|Hypothèse\s*:|Plan proposé|Plan prêt|Brouillon|Simulation|Snippet|Prospection|Fichier suggéré)/im.test(
      t,
    ) &&
    !/^\s*#{1,3}\s+\S/m.test(t) &&
    /[.!?…]/.test(t) &&
    !/^\s*(\d+\.|[-•*])\s+\S/m.test(t)
  ) {
    return false;
  }

  const lines = t.split(/\n/).filter((l) => l.trim().length > 0);
  if (lines.length <= 1 && t.length < 160) return false;

  // Uniquement structure document explicite (pas « long texte = fichier »)
  return (
    /^(À\s*:|Objet\s*:|Objectif\s*:|Hypothèse\s*:|Plan proposé|Plan prêt|Brouillon|Simulation|Snippet|Prospection|Fichier suggéré)/im.test(
      t,
    ) ||
    /^\s*(\d+\.|[-•*])\s+\S/m.test(t) ||
    /^\s*#{1,3}\s+\S/m.test(t) ||
    (lines.length >= 4 &&
      lines.filter((l) => /:\s*\S/.test(l)).length >= 3)
  );
}


function suggestPath(
  msgText: string,
  lang: string,
  projectRoot?: string | null,
): string {
  const created = msgText.match(/Fichier créé[^`]*`([^`]+)`/i);
  if (created) return created[1];
  const suggested = msgText.match(/Fichier suggéré\s*:\s*`([^`]+)`/i);
  if (suggested) {
    const s = suggested[1];
    if (projectRoot && !s.startsWith("/") && !s.startsWith("~")) {
      return `${projectRoot.replace(/\/$/, "")}/${s}`;
    }
    return s;
  }
  const named = msgText.match(
    /([\w./~\-]+\.(?:py|txt|md|json|ts|tsx|js|jsx|css|html|csv|sh|yml|yaml|toml))/i,
  );
  if (named) {
    const s = named[1];
    if (projectRoot && !s.startsWith("/") && !s.startsWith("~")) {
      return `${projectRoot.replace(/\/$/, "")}/${s}`;
    }
    return s;
  }
  const ext =
    lang.startsWith("py")
      ? "py"
      : lang === "typescript" || lang === "ts"
        ? "ts"
        : lang === "javascript" || lang === "js"
          ? "js"
          : lang === "tsx"
            ? "tsx"
            : lang === "md" || lang === "markdown"
              ? "md"
              : lang === "code" || lang === "snippet"
                ? "txt"
                : lang === "txt" || lang === "text" || lang === "plain"
                  ? "txt"
                  : lang || "txt";
  const rel = `snippets/sindia.${ext}`;
  if (projectRoot) {
    return `${projectRoot.replace(/\/$/, "")}/${rel}`;
  }
  return rel;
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
  artifactId,
  onOpenMailWorkspace,
  defaultPath,
}: {
  lang: string;
  body: string;
  artifactId?: string;
  onOpenMailWorkspace?: (artifactId: string) => void;
  defaultPath?: string;
}) {
  const isMail = lang.toLowerCase() === "mail";
  const isInvoice =
    lang.toLowerCase() === "invoice" ||
    lang.toLowerCase() === "facture" ||
    lang.toLowerCase() === "pdf";
  const canWrite = !isMail && !isInvoice && Boolean(defaultPath);
  const [text, setText] = useState(initial);
  const [path, setPath] = useState(defaultPath || "");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const label = docLabel(lang);
  const invoiceTitle =
    isInvoice
      ? initial.match(/^title\s*:\s*(.+)$/im)?.[1]?.trim() || "Facture PDF"
      : null;

  useLayoutEffect(() => {
    if (!isMail) return;
    const el = areaRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${el.scrollHeight}px`;
  }, [isMail, text]);

  async function onCopy() {
    try {
      await navigator.clipboard.writeText(text);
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
      const res = await writeLocalFile(p, text);
      setStatus(res.ok ? `Fichier créé : ${res.path}` : res.error || "échec");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "échec écriture");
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
          {canWrite ? (
            <button
              type="button"
              className="bubble-code-btn bubble-code-btn-send"
              disabled={busy}
              onClick={() => void onWrite()}
            >
              Créer le fichier
            </button>
          ) : null}
          {(isMail || isInvoice) && artifactId && onOpenMailWorkspace ? (
            <button
              type="button"
              className="bubble-code-btn bubble-code-btn-send"
              onClick={() => onOpenMailWorkspace(artifactId)}
            >
              Ouvrir dans Workspace
            </button>
          ) : null}
        </>
      }
    >
      {canWrite ? (
        <div className="bubble-code-path">
          <label>
            chemin
            <input
              value={path}
              onChange={(e) => setPath(e.target.value)}
              spellCheck={false}
            />
          </label>
        </div>
      ) : null}
      {isMail ? (
        <textarea
          ref={areaRef}
          className="bubble-code-edit bubble-doc-edit bubble-doc-mail"
          value={text}
          readOnly
          spellCheck
          rows={1}
        />
      ) : isInvoice ? (
        <pre className="bubble-code-edit bubble-doc-edit bubble-doc-readonly">
          {invoiceTitle}
        </pre>
      ) : canWrite ? (
        <textarea
          className="bubble-code-edit bubble-doc-edit"
          value={text}
          onChange={(e) => setText(e.target.value)}
          spellCheck
          rows={Math.max(4, text.split("\n").length + 1)}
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
      setStatus(res.ok ? `Fichier créé : ${res.path}` : res.error || "échec");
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
            className="bubble-code-btn bubble-code-btn-send"
            disabled={busy}
            onClick={() => void onWrite()}
          >
            Créer le fichier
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
        rows={Math.max(4, code.split("\n").length + 1)}
      />
    </div>
  );
}

function renderTextPart(
  text: string,
  key: number,
  asDocument: boolean,
  msgText?: string,
  projectRoot?: string | null,
): ReactNode {
  const trimmed = text.replace(/^\n+|\n+$/g, "");
  if (!trimmed.trim()) return null;
  if (asDocument && isDocumentText(trimmed)) {
    return (
      <DocPanel
        key={key}
        lang="text"
        body={trimmed.trim()}
        defaultPath={suggestPath(msgText || trimmed, "txt", projectRoot)}
      />
    );
  }
  return (
    <pre key={key} className="bubble-text">
      {trimmed}
    </pre>
  );
}

export function MessageBubble({
  msg,
  pending,
  onOpenMailWorkspace,
  projectRoot,
  onDocumentsChanged,
}: Props) {
  const parts = useMemo(() => splitCodeFences(msg.text), [msg.text]);
  const hasFence = parts.some((p) => p.kind === "fence");
  const promoteDocs = msg.role === "assistant";
  const wholeDoc = !hasFence && promoteDocs && isDocumentText(msg.text);
  const hasPanel = hasFence || wholeDoc;

  const cls = ["bubble", msg.role, pending ? "pending" : "", hasPanel ? "has-panel" : ""]
    .filter(Boolean)
    .join(" ");

  let body: ReactNode;
  if (pending) {
    body = (
      <span className="bubble-typing" aria-label="S.I.N.D.I.A. réfléchit" role="status">
        <i />
        <i />
        <i />
      </span>
    );
  } else if (!hasFence) {
    if (wholeDoc) {
      body = (
        <div className="bubble-rich">
          <DocPanel
            lang="text"
            body={msg.text.trim()}
            defaultPath={suggestPath(msg.text, "txt", projectRoot)}
          />
        </div>
      );
    } else {
      body = <pre className="bubble-text">{msg.text}</pre>;
    }
  } else {
    let fenceIndex = 0;
    body = (
      <div className="bubble-rich">
        {parts.map((p, i) => {
          if (p.kind === "text") {
            return renderTextPart(
              p.text,
              i,
              promoteDocs,
              msg.text,
              projectRoot,
            );
          }
          const thisFence = fenceIndex;
          fenceIndex += 1;
          if ((p.lang || "").toLowerCase() === "hitl-doc") {
            const hitl = parseHitlDocPayload(p.body);
            if (hitl) {
              return (
                <HitlDocCard
                  key={i}
                  payload={hitl}
                  onDone={onDocumentsChanged}
                />
              );
            }
          }
          if ((p.lang || "").toLowerCase() === "hitl-plan") {
            const hitlPlan = parseHitlPlanPayload(p.body);
            if (hitlPlan) {
              return <HitlPlanCard key={i} payload={hitlPlan} />;
            }
          }
          if (isCodeLang(p.lang)) {
            return (
              <CodeBlock
                key={i}
                lang={p.lang}
                code={p.body}
                defaultPath={suggestPath(msg.text, p.lang, projectRoot)}
              />
            );
          }
          // Prose dans un fence text/txt → bulle chat, pas artefact éditable
          if (isChatProseFence(p.lang, p.body)) {
            return (
              <pre key={i} className="bubble-text">
                {p.body}
              </pre>
            );
          }
          const artId = artifactIdForFence(
            msg.id,
            thisFence,
            p.lang || "text",
            p.body,
          );
          const docLang = (p.lang || "text").toLowerCase();
          const writableDoc =
            docLang === "md" ||
            docLang === "markdown" ||
            docLang === "doc" ||
            docLang === "mail" ||
            docLang === "plan";
          return (
            <DocPanel
              key={i}
              lang={p.lang || "text"}
              body={p.body}
              artifactId={artId}
              onOpenMailWorkspace={onOpenMailWorkspace}
              defaultPath={
                writableDoc
                  ? suggestPath(
                      msg.text,
                      docLang === "markdown" ? "md" : "txt",
                      projectRoot,
                    )
                  : undefined
              }
            />
          );
        })}
      </div>
    );
  }

  return <article className={cls}>{body}</article>;
}
