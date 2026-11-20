import type { DocumentDetail } from "../api/documents";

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

export function isTextLike(doc: DocumentDetail): boolean {
  const mime = (doc.mime_type || "").toLowerCase();
  const name = (doc.filename || "").toLowerCase();
  return mime.startsWith("text/") || /\.(txt|md|csv|json|py|mdx)$/i.test(name);
}
