import { DEFAULT_USER_ID } from "../lib/identity";

export type PhysBody = {
  id: string;
  x: number;
  y: number;
  vx: number;
  vy: number;
  theta?: number;
  mass?: number;
  shape: "circle" | "aabb" | string;
  radius?: number;
  w?: number;
  h?: number;
  static?: boolean;
  label?: string;
  on_ground?: boolean;
  falling?: boolean;
};

export type PhysState = {
  scene?: string;
  t?: number;
  dt?: number;
  g?: number;
  bounds?: { xmin: number; xmax: number; ymin: number; ymax: number };
  bodies?: PhysBody[];
  events?: Array<Record<string, unknown>>;
  last_step_events?: Array<Record<string, unknown>>;
  meta?: { description?: string };
  user_id?: string;
};

async function j<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export async function physScenes(): Promise<{ ok: boolean; scenes: Array<{ id: string; label: string }> }> {
  return j(await fetch("/world/phys/scenes", { credentials: "include" }));
}

export async function physGetState(userId = DEFAULT_USER_ID): Promise<{
  ok: boolean;
  state: PhysState;
  status?: Record<string, unknown>;
}> {
  const q = new URLSearchParams({ user_id: userId });
  return j(await fetch(`/world/phys/state?${q}`, { credentials: "include" }));
}

export async function physReset(
  scene: string,
  userId = DEFAULT_USER_ID,
): Promise<{ ok: boolean; state: PhysState }> {
  return j(
    await fetch("/world/phys/reset", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, scene }),
    }),
  );
}

export async function physStep(
  opts: { n?: number; dt?: number; symbolize?: boolean; userId?: string } = {},
): Promise<{
  ok: boolean;
  state: PhysState;
  events?: Array<Record<string, unknown>>;
  summary?: Record<string, unknown>;
}> {
  return j(
    await fetch("/world/phys/step", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: opts.userId || DEFAULT_USER_ID,
        n: opts.n ?? 1,
        dt: opts.dt,
        symbolize: opts.symbolize ?? false,
      }),
    }),
  );
}

export async function physSimulate(
  opts: { n?: number; scene?: string; userId?: string } = {},
): Promise<{ ok: boolean; summary?: Record<string, unknown>; events?: unknown[] }> {
  return j(
    await fetch("/world/phys/simulate", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: opts.userId || DEFAULT_USER_ID,
        n: opts.n ?? 60,
        scene: opts.scene,
        from_saved: !opts.scene,
      }),
    }),
  );
}

export async function physPredict(userId = DEFAULT_USER_ID, n = 60) {
  return j(
    await fetch("/world/phys/predict", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, n }),
    }),
  );
}

export async function physCalibrate(userId = DEFAULT_USER_ID) {
  const q = new URLSearchParams({ user_id: userId });
  return j(
    await fetch(`/world/phys/calibrate?${q}`, {
      method: "POST",
      credentials: "include",
    }),
  );
}

export type PhysPhoneSample = {
  ax?: number;
  ay?: number;
  az?: number;
  gx?: number;
  gy?: number;
  gz?: number;
  pitch?: number;
  roll?: number;
  yaw?: number;
  ts?: string;
  capteur?: string;
  obs_id?: string;
};

export async function physPhoneSample(
  samples: PhysPhoneSample | PhysPhoneSample[],
  opts: { userId?: string; symbolize?: boolean; obsId?: string } = {},
) {
  const rows = Array.isArray(samples) ? samples : [samples];
  return j(
    await fetch("/world/phys/phone/sample", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: opts.userId || DEFAULT_USER_ID,
        samples: rows,
        symbolize: opts.symbolize ?? true,
        obs_id: opts.obsId ?? null,
      }),
    }),
  ) as Promise<{
    ok: boolean;
    n_added?: number;
    n_total?: number;
    last?: Record<string, unknown>;
    symbols?: Record<string, unknown>;
    error?: string;
  }>;
}

export async function physPhoneStatus(userId = DEFAULT_USER_ID, limit = 5) {
  const q = new URLSearchParams({
    user_id: userId,
    limit: String(limit),
  });
  return j(
    await fetch(`/world/phys/phone?${q}`, { credentials: "include" }),
  ) as Promise<{
    ok: boolean;
    n_samples?: number;
    last?: Record<string, unknown> | null;
    recent?: Record<string, unknown>[];
    updated_at?: string;
  }>;
}
