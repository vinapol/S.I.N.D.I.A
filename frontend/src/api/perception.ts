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
  userId = "moise", limit = 50,
): Promise<PerceptionJournal> {
  const res = await fetch(
    `/perception?user_id=${encodeURIComponent(userId)}&limit=${limit}`,
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error("journal indisponible");
  return data.data as PerceptionJournal;
}

export async function runPerceptionNow(userId = "moise") {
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
  userId = "moise",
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

export async function deletePerceptionJob(jobId: string, userId = "moise") {
  const q = `user_id=${encodeURIComponent(userId)}`;
  const res = await fetch(
    `/perception/${encodeURIComponent(jobId)}?${q}`, { method: "DELETE" },
  );
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
