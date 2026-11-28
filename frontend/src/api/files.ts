import { DEFAULT_USER_ID } from "../lib/identity";
export async function writeLocalFile(
  path: string,
  content: string,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; path?: string; error?: string }> {
  const res = await fetch("/files/write", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, path, content }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function readLocalFile(
  path: string,
  userId = DEFAULT_USER_ID,
  maxChars = 0,
): Promise<{
  ok: boolean;
  path?: string;
  error?: string;
  data?: Array<{ path: string; name: string; text: string }>;
  chars?: number;
}> {
  const res = await fetch("/files/read", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: userId,
      path,
      max_chars: maxChars,
    }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export type FileTreeEntry = {
  name: string;
  path: string;
  rel: string;
  kind: "file" | "dir";
  depth: number;
};

export async function listLocalFiles(
  opts: {
    userId?: string;
    path?: string | null;
    maxEntries?: number;
    maxDepth?: number;
  } = {},
): Promise<{
  ok: boolean;
  root?: string;
  error?: string;
  data?: FileTreeEntry[];
  count?: number;
  truncated?: boolean;
}> {
  const res = await fetch("/files/list", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: opts.userId || DEFAULT_USER_ID,
      path: opts.path || null,
      max_entries: opts.maxEntries ?? 400,
      max_depth: opts.maxDepth ?? 6,
    }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
