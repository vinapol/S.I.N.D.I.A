import { DEFAULT_USER_ID } from "../lib/identity";

export type DigestRun = {
  kind?: string;
  day?: string;
  at?: string;
  ok?: boolean;
  text?: string;
  error?: string;
};

export type DailyStatus = {
  ok?: boolean;
  reply?: string;
  day?: string;
  ensured?: boolean;
  open?: number;
  self_improve?: string;
  goals?: Array<string | { id?: string; title?: string; status?: string }>;
  plans?: Array<
    string | { id?: string; goal?: string; title?: string; status?: string }
  >;
  data?: {
    goals?: Array<string | { id?: string; title?: string; status?: string }>;
    plans?: Array<
      string | { id?: string; goal?: string; title?: string; status?: string }
    >;
    text?: string;
  };
  error?: string;
  briefing?: { text?: string; reply?: string } | string;
  text?: string;
  kind?: string;
  last?: DigestRun;
  last_morning?: DigestRun;
  last_evening?: DigestRun;
  open_goals?: string[];
  recent_facts?: string[];
};

export async function fetchDailyStatus(
  userId = DEFAULT_USER_ID,
): Promise<DailyStatus> {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/assist/daily/status?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function ensureDailyPack(
  userId = DEFAULT_USER_ID,
): Promise<DailyStatus> {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/assist/daily/ensure?${q}`, { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function announceBriefing(
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; reply?: string; error?: string }> {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/assist/briefing/announce?${q}`, { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fetchDigestStatus(
  userId = DEFAULT_USER_ID,
): Promise<DailyStatus> {
  const q = new URLSearchParams({ user_id: userId });
  const res = await fetch(`/assist/digest/status?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function runDigest(
  kind: "morning" | "evening",
  userId = DEFAULT_USER_ID,
  force = false,
): Promise<DailyStatus> {
  const q = new URLSearchParams({
    user_id: userId,
    kind,
    force: force ? "1" : "0",
  });
  const res = await fetch(`/assist/digest/run?${q}`, { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fetchStructuredTemplates(): Promise<{
  ok: boolean;
  types?: string[];
  catalog?: Record<string, { label: string; required_sections: string[] }>;
  examples?: Array<{ type: string; label?: string; file: string }>;
  error?: string;
}> {
  const res = await fetch("/documents/structured/templates");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
