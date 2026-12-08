/** API lexiques L2/L3 — CSRF via installAuthFetch (credentials + X-SINDIA-Request). */

export type LexiconSummary = {
  name: string;
  base_version: number;
  user_version: number;
  groups: Record<string, string[]>;
  texts?: Record<string, string>;
};

export type LexiconCandidate = {
  id: string;
  short_id: number;
  user_id: string;
  lexicon: string;
  grp: string;
  value: string;
  op: "add" | "remove";
  statut: "pending" | "active" | "rejected" | "retired";
  source: string;
  trigger?: Record<string, unknown>;
  evidence?: unknown[];
  witness_report?: Record<string, unknown> | null;
  version?: number | null;
  created_at?: string;
};

async function readJson<T>(res: Response): Promise<T> {
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json() as Promise<T>;
}

export async function listLexicons(): Promise<{
  ok: boolean;
  items: LexiconSummary[];
}> {
  const res = await fetch("/lexicons", { credentials: "include" });
  return readJson(res);
}

export async function getLexicon(
  name: string,
): Promise<{ ok: boolean; error?: string } & Partial<LexiconSummary>> {
  const res = await fetch(`/lexicons/${encodeURIComponent(name)}`, {
    credentials: "include",
  });
  return readJson(res);
}

export async function listLexiconCandidates(opts?: {
  lexicon?: string;
  statut?: string;
}): Promise<{ ok: boolean; items: LexiconCandidate[] }> {
  const q = new URLSearchParams();
  if (opts?.lexicon) q.set("lexicon", opts.lexicon);
  if (opts?.statut) q.set("statut", opts.statut);
  const qs = q.toString();
  const res = await fetch(`/lexicons/candidates${qs ? `?${qs}` : ""}`, {
    credentials: "include",
  });
  return readJson(res);
}

export async function decideLexiconCandidate(
  entryId: string,
  accept: boolean,
): Promise<{
  ok: boolean;
  error?: string;
  reply?: string;
  entry?: LexiconCandidate;
  witness_report?: Record<string, unknown>;
}> {
  const res = await fetch(
    `/lexicons/candidates/${encodeURIComponent(entryId)}/decide`,
    {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ accept }),
    },
  );
  return readJson(res);
}

export async function rollbackLexicon(
  name: string,
  toVersion: number,
): Promise<{ ok: boolean; error?: string; reply?: string; retired?: unknown[] }> {
  const q = new URLSearchParams({ to_version: String(toVersion) });
  const res = await fetch(
    `/lexicons/${encodeURIComponent(name)}/rollback?${q}`,
    {
      method: "POST",
      credentials: "include",
    },
  );
  return readJson(res);
}
