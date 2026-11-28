import type { Msg } from "../types/chat";

export type FencePart =
  | { kind: "text"; text: string }
  | { kind: "fence"; lang: string; body: string };

/** Langages traités comme éditeur de code (chemin + Écrire). */
export const CODE_LANGS = new Set([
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
  invoice: "facture",
  facture: "facture",
  pdf: "pdf",
};

export type ArtifactKind = "code" | "mail" | "texte" | "document";

export type WorkspaceArtifact = {
  id: string;
  msgId: string;
  kind: ArtifactKind;
  lang: string;
  title: string;
  body: string;
  short: string;
  /** Provenance externe (alerte mail / Slack). */
  source?: "alert-mail" | "alert-slack" | "chat";
  alertId?: string;
  ref?: string | null;
};

/** Construit un artefact Workspace depuis une alerte perception. */
export function artifactFromChannelAlert(alert: {
  id: string;
  channel: string;
  title: string;
  body: string;
  ref?: string | null;
}): WorkspaceArtifact | null {
  const channel = (alert.channel || "").toLowerCase();
  if (channel === "mail" || channel === "gmail") {
    const subject = alert.title.replace(/^Mail\s*:\s*/i, "").trim() || alert.title;
    const fromMatch = alert.body.match(/^De\s+(.+?)\s+[—\-–]\s*/u);
    const from = fromMatch?.[1]?.trim() || "?";
    const snippet = alert.body.replace(/^De\s+.+?\s+[—\-–]\s*/u, "").trim();
    const lines = [
      `De: ${from}`,
      `Objet: ${subject}`,
      alert.ref ? `Ref: ${alert.ref}` : null,
      "",
      snippet || "(aperçu vide)",
    ].filter((x) => x !== null) as string[];
    return {
      id: `alert:${alert.id}`,
      msgId: `alert:${alert.id}`,
      kind: "mail",
      lang: "mail-in",
      title: subject,
      body: lines.join("\n"),
      short: "IN",
      source: "alert-mail",
      alertId: alert.id,
      ref: alert.ref ?? null,
    };
  }
  if (channel === "slack") {
    return {
      id: `alert:${alert.id}`,
      msgId: `alert:${alert.id}`,
      kind: "texte",
      lang: "slack",
      title: alert.title || "Slack",
      body: alert.body || "",
      short: "SLK",
      source: "alert-slack",
      alertId: alert.id,
      ref: alert.ref ?? null,
    };
  }
  if (channel === "codeur") {
    const lines = [
      alert.body || "",
      alert.ref ? `\nTexer : ${alert.ref}` : null,
    ].filter(Boolean);
    return {
      id: `alert:${alert.id}`,
      msgId: `alert:${alert.id}`,
      kind: "texte",
      lang: "codeur",
      title: alert.title || "Codeur",
      body: lines.join("\n"),
      short: "CDR",
      source: "alert-codeur",
      alertId: alert.id,
      ref: alert.ref ?? null,
    };
  }
  return null;
}

/** Prompt chat pour faire rédiger une réponse par S.I.N.D.I.A. */
export function replyPromptForArtifact(art: WorkspaceArtifact): string {
  if (art.source === "alert-mail" || art.lang === "mail-in") {
    return [
      "Rédige une réponse à ce mail reçu.",
      "Propose un brouillon prêt à envoyer dans un bloc ```mail avec les champs À, Objet et le corps.",
      "",
      "--- Mail reçu ---",
      art.body,
      "---",
    ].join("\n");
  }
  if (art.source === "alert-slack" || art.lang === "slack") {
    return [
      "Rédige une réponse courte à ce message Slack.",
      "",
      "--- Message ---",
      `${art.title}\n${art.body}`,
      "---",
    ].join("\n");
  }
  return `Aide-moi à répondre à propos de : ${art.title}`;
}

export function isCodeLang(lang: string): boolean {
  return CODE_LANGS.has(lang.toLowerCase());
}

export function docLabel(lang: string): string {
  const key = lang.toLowerCase() || "texte";
  return DOC_LABELS[key] || key;
}

/** Découpe le message en texte + blocs ```lang ... ```. */
export function splitCodeFences(raw: string): FencePart[] {
  const parts: FencePart[] = [];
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

/** Extrait media:/title: d’un bloc ```invoice. */
export function parseInvoiceFence(body: string): {
  title?: string;
  media?: string;
  client?: string;
} {
  const title = body.match(/^title\s*:\s*(.+)$/im)?.[1]?.trim();
  const media = body.match(/^media\s*:\s*(\S+)/im)?.[1]?.trim();
  const client = body.match(/^client\s*:\s*(.+)$/im)?.[1]?.trim();
  return { title, media, client };
}

export function isInvoiceLang(lang: string): boolean {
  const l = lang.toLowerCase();
  return l === "invoice" || l === "facture" || l === "pdf";
}

function artifactKind(lang: string): ArtifactKind {
  const l = lang.toLowerCase();
  if (l === "mail") return "mail";
  if (isCodeLang(l)) return "code";
  if (l === "text" || l === "plain" || l === "md" || l === "markdown") {
    return "texte";
  }
  return "document";
}

function artifactShort(kind: ArtifactKind, lang: string): string {
  if (kind === "code") {
    if (lang.startsWith("py")) return "PY";
    if (lang === "ts" || lang === "tsx") return "TS";
    if (lang === "js" || lang === "jsx") return "JS";
    return lang.slice(0, 4).toUpperCase() || "CODE";
  }
  if (kind === "mail") return "MAIL";
  if (kind === "texte") return "TXT";
  if (isInvoiceLang(lang)) return "FAC";
  return "DOC";
}

function artifactTitle(kind: ArtifactKind, lang: string, body: string, index: number): string {
  const first = body.trim().split("\n")[0]?.slice(0, 64) || "";
  if (kind === "mail") {
    const sujet = body.match(/^(?:Objet|Subject)\s*:\s*(.+)$/im);
    return sujet?.[1]?.trim() || first || `Brouillon mail ${index + 1}`;
  }
  if (isInvoiceLang(lang)) {
    const inv = parseInvoiceFence(body);
    return inv.title || first || `Facture ${index + 1}`;
  }
  if (kind === "code") {
    const path = body.match(/Fichier suggéré\s*:\s*`([^`]+)`/i);
    return path?.[1] || first || `snippet.${lang || "txt"}`;
  }
  return first || `${docLabel(lang)} ${index + 1}`;
}

/** Id stable d’un fence dans un message (aligné MessageBubble ↔ Workspace). */
export function artifactIdForFence(
  msgId: string,
  fenceIndex: number,
  lang: string,
): string {
  return `${msgId}:f${fenceIndex}:${lang || "text"}`;
}

/** Extrait les fences des messages assistant → artefacts Workspace. */
export function extractArtifactsFromMessages(messages: Msg[]): WorkspaceArtifact[] {
  const out: WorkspaceArtifact[] = [];
  let n = 0;
  for (const msg of messages) {
    if (msg.role !== "assistant") continue;
    const parts = splitCodeFences(msg.text);
    let fenceIndex = 0;
    for (const p of parts) {
      if (p.kind !== "fence") continue;
      const body = p.body.trim();
      if (!body) {
        fenceIndex += 1;
        continue;
      }
      const kind = artifactKind(p.lang);
      const title = artifactTitle(kind, p.lang, p.body, n);
      out.push({
        id: artifactIdForFence(msg.id, fenceIndex, p.lang || "text"),
        msgId: msg.id,
        kind,
        lang: p.lang || "text",
        title,
        body: p.body,
        short: artifactShort(kind, p.lang),
        source: "chat",
      });
      n += 1;
      fenceIndex += 1;
    }
  }
  return out;
}
