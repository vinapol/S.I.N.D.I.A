import type { DocumentDetail } from "../api/documents";

/** MIME Office Open XML (docx / xlsx / pptx…) — contient « xml » mais n’est pas du XML texte. */
function isOfficeOpenXmlMime(mime: string): boolean {
  return (
    mime.includes("openxmlformats") ||
    mime.includes("officedocument") ||
    mime.includes("ms-powerpoint") ||
    mime.includes("ms-excel") ||
    mime.includes("msword")
  );
}

export function isPdf(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  return mime === "application/pdf" || name.endsWith(".pdf");
}

export function isImage(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  return mime.startsWith("image/") || /\.(png|jpe?g|webp|gif)$/i.test(name);
}

export function isPptx(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  return (
    name.endsWith(".pptx") ||
    name.endsWith(".ppt") ||
    mime.includes("presentationml") ||
    mime.includes("ms-powerpoint") ||
    mime === "application/vnd.ms-powerpoint"
  );
}

export function isDocx(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  return (
    name.endsWith(".docx") ||
    name.endsWith(".doc") ||
    mime.includes("wordprocessingml") ||
    mime === "application/msword"
  );
}

export function isHtml(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  return (
    mime.includes("text/html") ||
    mime.includes("application/xhtml") ||
    /\.html?$/i.test(name)
  );
}

export function isMarkdown(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  return (
    mime.includes("markdown") ||
    mime.includes("text/x-markdown") ||
    /\.(md|mdx)$/i.test(name)
  );
}

export function isXml(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  // Évite docx/xlsx/pptx (MIME openxmlformats contient « xml »)
  if (isPptx(doc) || isDocx(doc) || isOfficeOpenXmlMime(mime)) return false;
  if (/\.(docx|doc|xlsx|pptx|ppt|odt|ods|odp)$/i.test(name)) return false;
  return (
    mime.includes("xml") ||
    mime.includes("application/xml") ||
    mime.includes("text/xml") ||
    /\.xml$/i.test(name)
  );
}

/** Source XML technique — on privilégie le .md / .html dans l’UI. */
export function isStructuredSourceXml(doc: {
  filename?: string | null;
  title?: string | null;
}): boolean {
  const name = (doc.filename || "").toLowerCase();
  const title = (doc.title || "").toLowerCase();
  return name.endsWith(".source.xml") || title.includes("source xml");
}

export function isTextLike(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  if (isPptx(doc) || isDocx(doc) || isOfficeOpenXmlMime(mime)) return false;
  if (isHtml(doc) || isXml(doc)) return true;
  return (
    mime.startsWith("text/") ||
    /\.(txt|md|mdx|csv|json|py|xml|html?)$/i.test(name)
  );
}
