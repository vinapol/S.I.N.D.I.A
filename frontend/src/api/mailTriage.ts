import { fetchJsonRetry, httpErrorMessage } from "./fetchRetry";
import { DEFAULT_USER_ID } from "../lib/identity";

export type MailTriageGuess = "promo" | "utile" | "incertain";

export type MailTriageItem = {
  id: string;
  gmail_id: string;
  thread_id?: string;
  from_addr?: string;
  subject?: string;
  snippet?: string;
  guess: MailTriageGuess;
  score?: number;
  reasons?: string[];
  statut?: string;
  plan_id?: string;
  batch_id?: string;
  created_at?: string;
};

export async function listMailTriage(
  userId = DEFAULT_USER_ID,
  limit = 200,
): Promise<{
  ok: boolean;
  data: MailTriageItem[];
  count: number;
}> {
  const q = new URLSearchParams({
    user_id: userId,
    limit: String(limit),
  });
  const res = await fetchJsonRetry(`/assist/mail/triage?${q}`);
  if (!res.ok) throw new Error(httpErrorMessage(res));
  return res.json();
}

export async function runMailTriage(
  userId = DEFAULT_USER_ID,
  force = true,
  opts?: { train?: boolean; limit?: number },
): Promise<{
  ok: boolean;
  reply?: string;
  promo?: number;
  utile?: number;
  incertain?: number;
  classified?: number;
  plan?: { id: string; goal?: string } | null;
  error?: string;
  hint?: string;
}> {
  const q = new URLSearchParams({
    user_id: userId,
    force: force || Boolean(opts?.train) ? "true" : "false",
  });
  if (opts?.train) q.set("train", "true");
  if (opts?.limit) q.set("limit", String(opts.limit));
  const res = await fetchJsonRetry(`/assist/mail/triage/run?${q}`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(httpErrorMessage(res));
  return res.json();
}

export async function learnMailTriage(userId = DEFAULT_USER_ID): Promise<{
  ok: boolean;
  reply?: string;
  learned?: number;
  error?: string;
}> {
  const res = await fetchJsonRetry(
    `/assist/mail/triage/learn?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(httpErrorMessage(res));
  return res.json();
}

export async function setMailTriageGuess(
  id: string,
  guess: MailTriageGuess,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; error?: string }> {
  const res = await fetchJsonRetry(
    `/assist/mail/triage/${encodeURIComponent(id)}/guess`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, guess }),
    },
  );
  if (!res.ok) throw new Error(httpErrorMessage(res));
  return res.json();
}

export async function applyMailTriage(userId = DEFAULT_USER_ID): Promise<{
  ok: boolean;
  reply?: string;
  error?: string;
  hint?: string;
  archived?: number;
  labeled_utile?: number;
}> {
  const res = await fetchJsonRetry(
    `/assist/mail/triage/apply?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(httpErrorMessage(res));
  return res.json();
}

export async function rejectMailTriage(userId = DEFAULT_USER_ID): Promise<{
  ok: boolean;
  reply?: string;
  error?: string;
}> {
  const res = await fetchJsonRetry(
    `/assist/mail/triage/reject?user_id=${encodeURIComponent(userId)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(httpErrorMessage(res));
  return res.json();
}
