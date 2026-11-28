import { DEFAULT_USER_ID } from "../lib/identity";
export type DocumentSummary = {
  id: string;
  title: string;
  filename: string;
  mime_type?: string;
  byte_size?: number;
  created_at?: string;
  has_text?: boolean;
};

export type DocumentDetail = DocumentSummary & {
  text?: string;
  text_length?: number;
  file_url?: string;
  can_preview?: boolean;
};

export async function listDocuments(userId = DEFAULT_USER_ID) {
  const res = await fetch(`/documents?user_id=${encodeURIComponent(userId)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{ ok: boolean; data?: DocumentSummary[]; error?: string }>;
}

export async function getDocument(documentId: string, userId = DEFAULT_USER_ID) {
  const q = `user_id=${encodeURIComponent(userId)}`;
  const res = await fetch(`/documents/${encodeURIComponent(documentId)}?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{ ok: boolean; data?: DocumentDetail; error?: string }>;
}

export function documentFileUrl(documentId: string, userId = DEFAULT_USER_ID) {
  const q = `user_id=${encodeURIComponent(userId)}`;
  return `/documents/${encodeURIComponent(documentId)}/file?${q}`;
}

export async function deleteDocument(documentId: string, userId = DEFAULT_USER_ID) {
  const q = `user_id=${encodeURIComponent(userId)}`;
  const res = await fetch(`/documents/${encodeURIComponent(documentId)}?${q}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<{ ok: boolean; id?: string; error?: string }>;
}
