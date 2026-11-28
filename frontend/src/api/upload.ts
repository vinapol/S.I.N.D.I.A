import { DEFAULT_USER_ID } from "../lib/identity";
export type UploadResult = {
  ok: boolean;
  data?: {
    id?: string;
    title?: string;
    filename?: string;
    byte_size?: number;
  };
  text_preview?: string;
  has_text?: boolean;
  error?: string;
  rag_warning?: string;
};

export async function uploadDocument(
  file: File,
  opts: { userId?: string; title?: string } = {},
): Promise<UploadResult> {
  const body = new FormData();
  body.append("file", file);
  body.append("user_id", opts.userId ?? DEFAULT_USER_ID);
  if (opts.title) body.append("title", opts.title);
  const res = await fetch("/documents/upload", { method: "POST", body });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
