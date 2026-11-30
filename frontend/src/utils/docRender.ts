/** Rendu léger MD / XML structuré → HTML (aperçu Documents). */

function esc(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/** Markdown très simple (titres, listes, gras basique, paragraphes). */
export function markdownToPreviewHtml(md: string): string {
  const lines = (md || "").split(/\r?\n/);
  const parts: string[] = [];
  let inUl = false;
  const flushUl = () => {
    if (inUl) {
      parts.push("</ul>");
      inUl = false;
    }
  };
  for (const raw of lines) {
    const line = raw;
    if (line.startsWith("# ")) {
      flushUl();
      parts.push(`<h1>${inlineMd(line.slice(2))}</h1>`);
    } else if (line.startsWith("## ")) {
      flushUl();
      parts.push(`<h2>${inlineMd(line.slice(3))}</h2>`);
    } else if (line.startsWith("### ")) {
      flushUl();
      parts.push(`<h3>${inlineMd(line.slice(4))}</h3>`);
    } else if (/^[-*] \[ \] /.test(line)) {
      if (!inUl) {
        parts.push("<ul>");
        inUl = true;
      }
      parts.push(`<li>${inlineMd(line.replace(/^[-*] \[ \] /, ""))}</li>`);
    } else if (/^[-*] /.test(line)) {
      if (!inUl) {
        parts.push("<ul>");
        inUl = true;
      }
      parts.push(`<li>${inlineMd(line.replace(/^[-*] /, ""))}</li>`);
    } else if (!line.trim()) {
      flushUl();
      parts.push("<br/>");
    } else {
      flushUl();
      parts.push(`<p>${inlineMd(line)}</p>`);
    }
  }
  flushUl();
  return parts.join("\n");
}

function inlineMd(s: string): string {
  let out = esc(s);
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  return out;
}

/**
 * XML SINDIA `<document>` → HTML lisible.
 * Fallback : pretty-print échappé.
 */
export function structuredXmlToPreviewHtml(xml: string): string {
  const raw = (xml || "").trim();
  if (!raw) return "<p>(vide)</p>";
  try {
    const doc = new DOMParser().parseFromString(raw, "application/xml");
    const err = doc.querySelector("parsererror");
    if (err) throw new Error("parse");
    const root = doc.documentElement;
    if (!root || root.tagName.toLowerCase() !== "document") {
      return `<pre class="doc-text">${esc(raw)}</pre>`;
    }
    const type = root.getAttribute("type") || "";
    const meta = root.querySelector(":scope > meta");
    const title =
      meta?.querySelector("title")?.textContent?.trim() || "Document";
    const date = meta?.querySelector("date")?.textContent?.trim() || "";
    const people = Array.from(meta?.querySelectorAll("person") || [])
      .map((p) => p.textContent?.trim() || "")
      .filter(Boolean);

    const bits: string[] = [`<h1>${esc(title)}</h1>`];
    const metaBits: string[] = [];
    if (type) metaBits.push(`<strong>Type:</strong> <code>${esc(type)}</code>`);
    if (date) metaBits.push(`<strong>Date:</strong> ${esc(date)}`);
    if (people.length) {
      metaBits.push(`<strong>Participants:</strong> ${esc(people.join(", "))}`);
    }
    if (metaBits.length) {
      bits.push(`<p class="doc-meta">${metaBits.join(" · ")}</p>`);
    }

    for (const section of Array.from(root.querySelectorAll(":scope > section"))) {
      const id = section.getAttribute("id") || "section";
      bits.push(`<h2>${esc(id.replace(/-/g, " "))}</h2>`);
      const paras = Array.from(section.querySelectorAll(":scope > p"));
      for (const p of paras) {
        const t = p.textContent?.trim();
        if (t) bits.push(`<p>${esc(t)}</p>`);
      }
      const items = Array.from(section.querySelectorAll(":scope > item"));
      const actions = Array.from(section.querySelectorAll(":scope > action"));
      if (items.length || actions.length) {
        bits.push("<ul>");
        for (const it of items) {
          bits.push(`<li>${esc(it.textContent?.trim() || "")}</li>`);
        }
        for (const a of actions) {
          const due = a.getAttribute("due");
          const label = a.textContent?.trim() || "";
          bits.push(
            `<li>${esc(label)}${due ? ` <em>(due ${esc(due)})</em>` : ""}</li>`,
          );
        }
        bits.push("</ul>");
      }
    }
    return bits.join("\n");
  } catch {
    return `<pre class="doc-text">${esc(raw)}</pre>`;
  }
}
