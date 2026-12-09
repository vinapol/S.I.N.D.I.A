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
  "hitl-plan": "plan",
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
  source?: "alert-mail" | "alert-slack" | "alert-codeur" | "chat";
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
  prestation?: string;
} {
  const title = body.match(/^title\s*:\s*(.+)$/im)?.[1]?.trim();
  const media = body.match(/^media\s*:\s*(\S+)/im)?.[1]?.trim();
  const client = body.match(/^client\s*:\s*(.+)$/im)?.[1]?.trim();
  const prestation = body.match(/^prestation\s*:\s*(.+)$/im)?.[1]?.trim();
  return { title, media, client, prestation };
}

export function isInvoiceLang(lang: string): boolean {
  const l = lang.toLowerCase();
  return l === "invoice" || l === "facture" || l === "pdf";
}

/** Fence plan HITL (proposition détaillée → carte, pas JSON brut). */
export function isHitlPlanLang(lang: string): boolean {
  return (lang || "").toLowerCase() === "hitl-plan";
}

function planGoalFromBody(body: string): string {
  try {
    const data = JSON.parse(body) as { goal?: string; plan_id?: string };
    const goal = (data.goal || "").replace(/^:\s*/, "").trim();
    if (goal) return goal.slice(0, 80);
  } catch {
    /* ignore */
  }
  return "";
}

function artifactKind(lang: string): ArtifactKind {
  const l = lang.toLowerCase();
  if (l === "mail") return "mail";
  if (isHitlPlanLang(l)) return "document";
  if (isCodeLang(l)) return "code";
  // Tableurs / notes .md → Docs (workspace Artefacts)
  if (l === "md" || l === "markdown" || l === "doc") return "document";
  if (l === "text" || l === "plain") return "texte";
  return "document";
}

function artifactShort(kind: ArtifactKind, lang: string): string {
  if (isHitlPlanLang(lang)) return "PLAN";
  if (kind === "code") {
    if (lang.startsWith("py")) return "PY";
    if (lang === "ts" || lang === "tsx") return "TS";
    if (lang === "js" || lang === "jsx") return "JS";
    return lang.slice(0, 4).toUpperCase() || "CODE";
  }
  if (kind === "mail") return "MAIL";
  if (kind === "texte") return "TXT";
  if (kind === "document" && (lang === "md" || lang === "markdown")) return "MD";
  if (isInvoiceLang(lang)) return "FAC";
  return "DOC";
}

function artifactTitle(kind: ArtifactKind, lang: string, body: string, index: number): string {
  const first = body.trim().split("\n")[0]?.slice(0, 64) || "";
  if (isHitlPlanLang(lang)) {
    return planGoalFromBody(body) || `Plan ${index + 1}`;
  }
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

/** Remplace le premier fence ```lang matching oldBody. */
export function replaceFenceInText(
  text: string,
  lang: string,
  oldBody: string,
  newBody: string,
): { text: string; replaced: boolean } {
  const wantLang = (lang || "text").toLowerCase();
  const wantBody = (oldBody || "").trim();
  if (!wantBody) return { text, replaced: false };
  const re = /```([a-zA-Z0-9_+-]*)\s*\n?([\s\S]*?)```/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text || "")) !== null) {
    const flang = (m[1] || "text").toLowerCase() || "text";
    const fbody = m[2].replace(/\n$/, "").trim();
    if (flang !== wantLang) continue;
    if (fbody !== wantBody) continue;
    const langOut = m[1] || lang || "text";
    const replacement = `\`\`\`${langOut}\n${(newBody || "").replace(/\s+$/, "")}\n\`\`\``;
    const next = `${text.slice(0, m.index)}${replacement}${text.slice(m.index + m[0].length)}`;
    return { text: next, replaced: true };
  }
  return { text, replaced: false };
}

/** Retire le premier fence ```lang matching body du texte (suppression réelle). */
export function stripFenceFromText(
  text: string,
  lang: string,
  body: string,
): { text: string; removed: boolean } {
  const wantLang = (lang || "text").toLowerCase();
  const wantBody = (body || "").trim();
  if (!wantBody) return { text, removed: false };
  const re = /```([a-zA-Z0-9_+-]*)\s*\n?([\s\S]*?)```/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text || "")) !== null) {
    const flang = (m[1] || "text").toLowerCase() || "text";
    const fbody = m[2].replace(/\n$/, "").trim();
    if (flang !== wantLang) continue;
    if (fbody !== wantBody) continue;
    const cleaned = `${text.slice(0, m.index)}${text.slice(m.index + m[0].length)}`
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    return { text: cleaned, removed: true };
  }
  return { text, removed: false };
}

/** Empreinte contenu (survit au rechargement : les msg.id UUID changent). */
export function artifactContentKey(lang: string, body: string): string {
  const raw = `${(lang || "text").toLowerCase()}\n${(body || "").trim()}`;
  let h = 2166136261;
  for (let i = 0; i < raw.length; i++) {
    h ^= raw.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return `c:${(h >>> 0).toString(36)}`;
}

/**
 * Id d’artefact aligné MessageBubble ↔ Workspace.
 * Priorité à l’empreinte contenu pour que « Supprimer » survive au refresh.
 */
export function artifactIdForFence(
  msgId: string,
  fenceIndex: number,
  lang: string,
  body?: string,
): string {
  const trimmed = (body || "").trim();
  if (trimmed) return artifactContentKey(lang, trimmed);
  return `${msgId}:f${fenceIndex}:${lang || "text"}`;
}

/** Fence text/txt/plain de prose chat — pas un artefact Workspace. */
export function isChatProseFence(lang: string, body: string): boolean {
  const l = (lang || "").toLowerCase();
  if (l && !["text", "txt", "plain", "output", "texte", ""].includes(l)) {
    return false;
  }
  const t = (body || "").trim();
  if (!t) return true;
  if (
    /^(À\s*:|Objet\s*:|Objectif\s*:|Plan proposé|Plan prêt|Brouillon|Fichier suggéré)/im.test(
      t,
    )
  ) {
    return false;
  }
  if (/^\s*#{1,3}\s+\S/m.test(t) || /^\s*(\d+\.|[-•*])\s+\S/m.test(t)) {
    return false;
  }
  return /[.!?…]/.test(t) || t.length < 80;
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
      // Chitchat en fence text → pas d'artefact éditable
      if (isChatProseFence(p.lang, p.body)) {
        fenceIndex += 1;
        continue;
      }
      const kind = artifactKind(p.lang);
      const title = artifactTitle(kind, p.lang, p.body, n);
      out.push({
        id: artifactIdForFence(msg.id, fenceIndex, p.lang || "text", p.body),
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
