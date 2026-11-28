import { DEFAULT_USER_ID } from "../lib/identity";
export type WorldState = {
  ok: boolean;
  user_id: string;
  machine?: {
    mesures?: Array<{
      metrique: string;
      valeur: number;
      unite?: string;
      anomalie?: boolean;
      mesure_at?: string;
    }>;
    anomalies?: unknown[];
    causal?: { active_rules?: number };
  };
  memoire?: {
    faits_recents?: Array<{ content: string; provenance?: string }>;
    par_provenance?: Record<string, number>;
  };
  code?: {
    snippets_passed?: Array<{ sujet?: string; verdict?: string }>;
    exploration?: {
      active?: boolean;
      sujets?: string[];
      files_remaining?: number;
      web?: { pending?: number };
    };
  };
  graphe?: {
    backend?: string;
    subsets?: number;
    instances?: number;
    pairs?: number;
  };
};

export async function getWorldState(userId = DEFAULT_USER_ID): Promise<WorldState> {
  const res = await fetch(
    `/world/state?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
