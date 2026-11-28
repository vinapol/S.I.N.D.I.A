import { DEFAULT_USER_ID } from "../lib/identity";
export type MailThread = {
  id: string;
  to_addr?: string;
  to?: string;
  subject: string;
  snippet?: string;
  sent_at?: string;
  due_relance_at?: string;
  statut?: string;
  relance_count?: number;
};

export async function listMailThreads(userId = DEFAULT_USER_ID): Promise<{
  ok: boolean;
  data: MailThread[];
  count: number;
}> {
  const res = await fetch(
    `/assist/mail/threads?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function listMailRelances(userId = DEFAULT_USER_ID): Promise<{
  ok: boolean;
  data: MailThread[];
  count: number;
  now?: string;
}> {
  const res = await fetch(
    `/assist/mail/relances?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function snoozeMailThread(
  id: string,
  days = 2,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; error?: string }> {
  const res = await fetch(`/assist/mail/threads/${encodeURIComponent(id)}/snooze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, days }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function closeMailThread(
  id: string,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; error?: string }> {
  const res = await fetch(
    `/assist/mail/threads/${encodeURIComponent(id)}/close?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function syncMailReplies(userId = DEFAULT_USER_ID): Promise<{
  ok: boolean;
  checked?: number;
  replied?: number;
  data?: MailThread[];
  error?: string;
}> {
  const res = await fetch(
    `/assist/mail/sync?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
