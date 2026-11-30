import { DEFAULT_USER_ID } from "../lib/identity";

export type DigitalSlot = {
  id: string;
  value: number | null;
  unit?: string;
  anomalie?: boolean;
  source?: string | null;
  confidence?: number;
  observed_at?: string | null;
};

export type DigitalState = {
  schema_version: number;
  user_id: string;
  t: string;
  read_only?: boolean;
  slot_order: string[];
  slots: Record<string, DigitalSlot>;
  summary?: {
    n_slots: number;
    n_observed: number;
    n_anomalies: number;
  };
};

export type WorldState = {
  ok: boolean;
  user_id: string;
  digital_state_v1?: boolean;
  state?: DigitalState | null;
  legacy?: {
    machine?: WorldState["machine"];
    memoire?: WorldState["memoire"];
    code?: WorldState["code"];
    mail?: WorldState["mail"];
    graphe?: WorldState["graphe"];
  };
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
  mail?: {
    pending?: number;
    promo?: number;
    utile?: number;
    incertain?: number;
  };
  graphe?: {
    backend?: string;
    subsets?: number;
    instances?: number;
    pairs?: number;
  };
};

/** Slots clés affichés dans le panneau monde (8–10). */
export const WORLD_PANEL_SLOT_IDS = [
  "machine.cpu_pct",
  "machine.ram_pct",
  "network.reachable",
  "mail.utile_pending",
  "code.snippets_passed_n",
  "web.facts_recent_n",
  "doc.facts_recent_n",
  "sindia.candidates_pending",
  "sindia.causal_rules_active",
  "web.wander_active",
] as const;

export async function getWorldState(userId = DEFAULT_USER_ID): Promise<WorldState> {
  const res = await fetch(
    `/world/state?user_id=${encodeURIComponent(userId)}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
