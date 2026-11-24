export type ExplorationStatus = {
  ok: boolean;
  active: boolean;
  targets: string[];
  interval_s: number;
  total_discovered: number;
  total_explored: number;
  total_remaining: number;
  facts_total: number;
  candidates_total: number;
  last_run: string | null;
  recent_history: Array<{
    file: string;
    time: string;
    facts: number;
    candidates: number;
  }>;
};

export type ChallengesStatus = {
  ok: boolean;
  level2_enabled: boolean;
  active: boolean;
  challenges: {
    total: number;
    pending: number;
    done: number;
  };
  snippets: {
    ok: boolean;
    passed: number;
    failed: number;
    skipped: number;
    error?: string;
  };
  recent_history: Array<{
    challenge_id: string;
    sujet: string;
    verdict: string;
    tentatives: number;
    time: string;
  }>;
  reason?: string;
  skipped?: boolean;
};

export async function getExplorationStatus(): Promise<ExplorationStatus> {
  const res = await fetch("/exploration");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function startExploration(
  targets?: string[],
  interval_s?: number,
): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ targets, interval_s }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function stopExploration(): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/stop", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function stepExploration(): Promise<any> {
  const res = await fetch("/exploration/step", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function resetExploration(): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/reset", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function getChallengesStatus(): Promise<ChallengesStatus> {
  const res = await fetch("/exploration/challenges");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function startChallenges(): Promise<ChallengesStatus> {
  const res = await fetch("/exploration/challenges/start", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function stopChallenges(): Promise<ChallengesStatus> {
  const res = await fetch("/exploration/challenges/stop", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function stepChallenge(): Promise<any> {
  const res = await fetch("/exploration/challenges/step", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function resetChallenges(): Promise<ChallengesStatus> {
  const res = await fetch("/exploration/challenges/reset", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
