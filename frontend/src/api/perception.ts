import { DEFAULT_USER_ID } from "../lib/identity";
// Phase 3 — Perception : journal (mesures + anomalies + jobs) et jobs capteurs.

export type PerceptionMesure = {
  id: number;
  capteur: string;
  metrique: string;
  valeur: number;
  unite: string;
  anomalie: boolean;
  mesure_at: string;
};

export type PerceptionJob = {
  id: string;
  capteur: string;
  intervalle_s: number;
  active: boolean;
  seuils: Record<string, number>;
  dernier_run: string | null;
};

export type PerceptionJournal = {
  mesures: PerceptionMesure[];
  jobs: PerceptionJob[];
};

export async function getPerceptionJournal(
  userId = DEFAULT_USER_ID, limit = 50,
): Promise<PerceptionJournal> {
  const res = await fetch(
    `/perception?user_id=${encodeURIComponent(userId)}&limit=${limit}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error("journal indisponible");
  return data.data as PerceptionJournal;
}

export async function runPerceptionNow(userId = DEFAULT_USER_ID) {
  const res = await fetch("/perception/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function upsertMachineJob(
  intervalle_s: number,
  seuils: Record<string, number>,
  userId = DEFAULT_USER_ID,
) {
  const res = await fetch("/perception", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: userId, capteur: "machine", intervalle_s, seuils, active: true,
    }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function deletePerceptionJob(jobId: string, userId = DEFAULT_USER_ID) {
  const q = `user_id=${encodeURIComponent(userId)}`;
  const res = await fetch(
    `/perception/${encodeURIComponent(jobId)}?${q}`, { method: "DELETE" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export type ChannelAlert = {
  id: string;
  channel: string;
  title: string;
  body: string;
  ref?: string | null;
  at?: string;
  acked?: boolean;
};

export async function listChannelAlerts(opts?: {
  include_acked?: boolean;
  limit?: number;
}): Promise<{
  ok: boolean;
  count: number;
  unacked: number;
  alerts: ChannelAlert[];
}> {
  const q = new URLSearchParams();
  if (opts?.include_acked) q.set("include_acked", "1");
  if (opts?.limit) q.set("limit", String(opts.limit));
  const res = await fetch(`/perception/alerts?${q}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function ackAlert(alertId: string) {
  const res = await fetch(
    `/perception/alerts/${encodeURIComponent(alertId)}/ack`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function ackAllAlerts() {
  const res = await fetch("/perception/alerts/ack-all", { method: "POST" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
