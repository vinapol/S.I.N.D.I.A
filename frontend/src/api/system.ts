// Moniteur système — instantané CPU / RAM / disque de la machine backend.

export type SystemSnapshot = {
  ok: boolean;
  cpu_pct: number;
  cores_pct: number[];
  n_cores: number;
  ram_used_gib: number;
  ram_total_gib: number;
  ram_pct: number;
  swap_pct: number;
  disk_used_gib: number;
  disk_total_gib: number;
  disk_pct: number;
  load5: number;
  uptime_h: number;
  top_mem: { pid: number; name: string; mem_pct: number }[];
};

export async function getSystem(): Promise<SystemSnapshot> {
  const res = await fetch("/system");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error("mesures indisponibles");
  return data as SystemSnapshot;
}
