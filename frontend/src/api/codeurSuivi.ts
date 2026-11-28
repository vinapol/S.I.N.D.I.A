export type CodeurSuiviItem = {
  id: string;
  title: string;
  status: string;
  statut?: string;
  texer_url?: string;
  codeur_url?: string;
  opportunity_id?: string;
  ref?: string | null;
  error?: string;
  at?: string;
  updated_at?: string;
};

export async function listCodeurSuivi(opts?: {
  includeClosed?: boolean;
  limit?: number;
}): Promise<{ ok: boolean; data: CodeurSuiviItem[]; count: number }> {
  const q = new URLSearchParams();
  if (opts?.includeClosed) q.set("include_closed", "1");
  if (opts?.limit) q.set("limit", String(opts.limit));
  const res = await fetch(`/assist/codeur/suivi?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function closeCodeurSuivi(
  id: string,
  reason: "done" | "no_reply" = "done",
): Promise<{ ok: boolean; error?: string; closed_reason?: string }> {
  const res = await fetch(
    `/assist/codeur/suivi/${encodeURIComponent(id)}/close`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
