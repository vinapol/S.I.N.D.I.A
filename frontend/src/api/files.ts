export async function writeLocalFile(
  path: string,
  content: string,
  userId = "moise",
): Promise<{ ok: boolean; path?: string; error?: string }> {
  const res = await fetch("/files/write", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, path, content }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
