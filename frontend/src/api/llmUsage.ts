import { DEFAULT_USER_ID } from "../lib/identity";

export type TokenBucket = {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  calls?: number;
  day?: string;
  month?: string;
};

export type LlmUsageSummary = {
  ok: boolean;
  user_id?: string;
  billable?: boolean;
  request?: TokenBucket;
  today?: TokenBucket;
  /** Tokens API payants du mois civil (UTC). */
  month?: TokenBucket;
  all_time?: TokenBucket;
  by_model?: Array<{ model: string; total_tokens: number; calls: number }>;
  error?: string;
};

export async function getLlmUsage(
  userId = DEFAULT_USER_ID,
): Promise<LlmUsageSummary> {
  const q = `user_id=${encodeURIComponent(userId)}`;
  const res = await fetch(`/llm/usage?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export function formatTokens(n: number | undefined | null): string {
  const v = Math.max(0, Number(n) || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(1)}M`;
  if (v >= 10_000) return `${Math.round(v / 1000)}k`;
  if (v >= 1000) return `${(v / 1000).toFixed(1)}k`;
  return String(v);
}
