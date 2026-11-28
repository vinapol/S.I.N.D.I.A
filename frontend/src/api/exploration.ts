import { DEFAULT_USER_ID } from "../lib/identity";
export type WebLinkEntry = {
  url: string;
  statut: string;
  seed?: boolean;
  title?: string;
  facts?: number;
  error?: string;
  added_at?: string;
  done_at?: string;
};

export type ExplorationStatus = {
  ok: boolean;
  active: boolean;
  targets: string[];
  sujets: string[];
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
  web?: {
    total: number;
    pending: number;
    done: number;
    failed: number;
  };
  web_facts_total?: number;
  web_history?: Array<{
    url: string;
    title?: string;
    time: string;
    ok: boolean;
    facts?: number;
    error?: string;
  }>;
  web_links?: WebLinkEntry[];
  links_added?: number;
};

export type ChallengesStatus = {
  ok: boolean;
  level2_enabled: boolean;
  active: boolean;
  sujets?: string[];
  challenges: {
    total: number;
    pending: number;
    done: number;
    passed?: number;
    max_difficulte?: number;
  };
  daily?: { count: number; max: number };
  lifetime_max?: number;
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
    langage?: string;
  }>;
  reason?: string;
  skipped?: boolean;
};

export type CodeSnippet = {
  id: string;
  langage: string;
  sujet: string;
  description: string;
  code: string;
  verdict: string;
  created_at?: string;
};

export async function getExplorationStatus(): Promise<ExplorationStatus> {
  const res = await fetch("/exploration");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function startExploration(
  targets?: string[],
  interval_s?: number,
  sujets?: string[],
): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ targets, interval_s, sujets }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function setExplorationSujets(
  sujets: string[],
): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/sujets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sujets }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function stopExploration(): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/stop", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function stepExploration(): Promise<unknown> {
  const res = await fetch("/exploration/step", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function resetExploration(): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/reset", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function addExplorationLinks(
  urls: string[],
  start = true,
): Promise<ExplorationStatus> {
  const res = await fetch("/exploration/links", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ urls, start }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function stepExplorationWeb(): Promise<unknown> {
  const res = await fetch("/exploration/step-web", { method: "POST" });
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

export async function stepChallenge(): Promise<unknown> {
  const res = await fetch("/exploration/challenges/step", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function resetChallenges(): Promise<ChallengesStatus> {
  const res = await fetch("/exploration/challenges/reset", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function listSnippets(opts?: {
  langage?: string;
  sujet?: string;
  limit?: number;
}): Promise<{ ok: boolean; snippets: CodeSnippet[]; error?: string }> {
  const q = new URLSearchParams();
  if (opts?.langage) q.set("langage", opts.langage);
  if (opts?.sujet) q.set("sujet", opts.sujet);
  if (opts?.limit) q.set("limit", String(opts.limit));
  const res = await fetch(`/exploration/snippets?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export type ProjectKind = "pro" | "code";

export type CodeProject = {
  id: string;
  name: string;
  kind?: ProjectKind;
  description?: string | null;
  root_path?: string | null;
  stack: string;
  active: boolean;
  remote_provider?: string | null;
};

export async function listProjects(): Promise<{
  ok: boolean;
  projects: CodeProject[];
}> {
  const res = await fetch("/assist/projects");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function createProject(body: {
  name: string;
  kind: ProjectKind;
  description?: string;
  root_path?: string;
  stack?: string;
  activate?: boolean;
}): Promise<{ ok: boolean; project?: CodeProject; error?: string }> {
  const res = await fetch("/assist/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: DEFAULT_USER_ID, ...body }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function activateProject(id: string): Promise<unknown> {
  const res = await fetch(`/assist/projects/${id}/activate`, { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function clearActiveProject(): Promise<unknown> {
  // /deactivate : ne peut pas être capturé par /{project_id} (405 Method Not Allowed)
  const res = await fetch("/assist/projects/deactivate?user_id=moise", {
    method: "POST",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function deleteProject(id: string): Promise<unknown> {
  const res = await fetch(`/assist/projects/${id}?user_id=moise`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
