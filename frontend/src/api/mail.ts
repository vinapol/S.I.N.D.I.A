import { DEFAULT_USER_ID } from "../lib/identity";
export type MailSendResult = {
  ok: boolean;
  reply?: string;
  error?: string;
  draft?: Record<string, unknown>;
};

/** Envoi HITL du brouillon (contenu édité du panneau). */
export async function sendMailDraft(
  panel: string,
  opts?: { userId?: string; to?: string; subject?: string; body?: string },
): Promise<MailSendResult> {
  const res = await fetch("/assist/mail/send", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: opts?.userId ?? DEFAULT_USER_ID,
      panel,
      to: opts?.to,
      subject: opts?.subject,
      body: opts?.body,
    }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
