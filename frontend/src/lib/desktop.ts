/** Pont Tauri + API HTTP (atelier CAD). Liste/lecture via backend en priorité. */

export type MeshMeta = {
  id: string;
  name: string;
  path: string;
  source: string;
  created_at: string;
  bytes: number;
  ops?: unknown[];
  atelier?: boolean;
};

export type PhotoJob = {
  id: string;
  status: string;
  progress: number;
  photos_dir: string;
  mesh_id: string | null;
  error: string | null;
  created_at: string;
};

export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const { invoke: inv } = await import("@tauri-apps/api/core");
  return inv<T>(cmd, args);
}

export async function desktopStatus(): Promise<Record<string, unknown> | null> {
  if (!isTauri()) return null;
  return invoke("sindia_desktop_status");
}

async function listMeshesHttp(): Promise<MeshMeta[]> {
  const res = await fetch("/cad/meshes", { credentials: "include" });
  if (res.status === 401) {
    throw new Error("Non authentifié — reconnecte-toi pour voir les pièces CAD.");
  }
  if (!res.ok) return [];
  const data = await res.json().catch(() => ({}));
  return Array.isArray(data?.meshes) ? (data.meshes as MeshMeta[]) : [];
}

async function listMeshesTauri(): Promise<MeshMeta[]> {
  if (!isTauri()) return [];
  try {
    return await invoke<MeshMeta[]>("sindia_list_meshes");
  } catch {
    return [];
  }
}

/** Fusion HTTP (atelier backend) + Tauri (imports locaux). */
export async function listMeshes(): Promise<MeshMeta[]> {
  const byId = new Map<string, MeshMeta>();
  let httpErr: Error | null = null;
  try {
    for (const m of await listMeshesHttp()) {
      if (m?.id) byId.set(m.id, m);
    }
  } catch (e) {
    httpErr = e instanceof Error ? e : new Error(String(e));
  }
  for (const m of await listMeshesTauri()) {
    if (m?.id && !byId.has(m.id)) byId.set(m.id, m);
  }
  const out = [...byId.values()];
  out.sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));
  if (out.length === 0 && httpErr) throw httpErr;
  return out;
}

function isCancel(err: unknown): boolean {
  const msg = err instanceof Error ? err.message : String(err);
  return /annul/i.test(msg);
}

/** Le dialogue natif s'ouvre côté Rust : le JS ne fournit pas le chemin. */
export async function importMeshPath(): Promise<MeshMeta | null> {
  if (!isTauri()) return null;
  try {
    return await invoke("sindia_import_mesh");
  } catch (err) {
    if (isCancel(err)) return null;
    throw err;
  }
}

export async function readMeshBytes(id: string): Promise<Uint8Array> {
  // Backend d'abord (même HOME que CadQuery / atelier)
  try {
    const res = await fetch(`/cad/mesh/${encodeURIComponent(id)}/file`, {
      credentials: "include",
    });
    if (res.status === 401) {
      throw new Error("Non authentifié — reconnecte-toi.");
    }
    if (res.ok) {
      return new Uint8Array(await res.arrayBuffer());
    }
  } catch (e) {
    if (e instanceof Error && /authentifié/i.test(e.message)) throw e;
    /* fallback Tauri */
  }
  if (isTauri()) {
    const raw = await invoke<number[]>("sindia_read_mesh_bytes", { id });
    return new Uint8Array(raw);
  }
  throw new Error(`Lecture mesh impossible (${id})`);
}

export async function depthCaptureDemo(label?: string): Promise<MeshMeta> {
  return invoke("sindia_depth_capture_demo", { label: label ?? null });
}

/** Le dossier est choisi par le dialogue natif Rust. */
export async function photoStart(): Promise<PhotoJob | null> {
  if (!isTauri()) return null;
  try {
    return await invoke("sindia_photo_start");
  } catch (err) {
    if (isCancel(err)) return null;
    throw err;
  }
}

export async function photoTick(jobId: string): Promise<PhotoJob> {
  return invoke("sindia_photo_tick", { jobId });
}

/** Enregistre sous un chemin choisi dans le dialogue natif. `defaultName` n'est qu'un libellé. */
export async function exportMeshCopy(id: string, defaultName?: string): Promise<string | null> {
  if (!isTauri()) return null;
  try {
    return await invoke("sindia_export_mesh_copy", {
      id,
      defaultName: defaultName ?? null,
    });
  } catch (err) {
    if (isCancel(err)) return null;
    throw err;
  }
}

export async function deleteMesh(id: string): Promise<MeshMeta> {
  // HTTP d'abord (supprime meshes + parts côté backend)
  try {
    const res = await fetch(`/cad/mesh/${encodeURIComponent(id)}`, {
      method: "DELETE",
      credentials: "include",
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401) {
      throw new Error("Non authentifié — reconnecte-toi.");
    }
    if (res.ok) {
      return {
        id,
        name: id,
        path: "",
        source: "deleted",
        created_at: new Date().toISOString(),
        bytes: 0,
        ...(data?.mesh ?? {}),
      };
    }
  } catch (e) {
    if (e instanceof Error && /authentifié/i.test(e.message)) throw e;
  }
  if (isTauri()) {
    return invoke("sindia_delete_mesh", { id });
  }
  throw new Error("Suppression impossible");
}

