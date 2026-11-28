import type { GestureFrame } from "./gestures";

type Vec3 = { x: number; y: number; z: number };

type GraphControls = {
  target: Vec3;
  update?: () => void;
};

/** API minimale de 3d-force-graph utilisée ici. */
export type GraphCameraApi = {
  cameraPosition: (
    pos?: Partial<Vec3>,
    lookAt?: Partial<Vec3>,
    transitionMs?: number,
  ) => Vec3 | void;
  controls: () => GraphControls;
};

/** Caméra générique (Three.js OrbitControls / CAD). */
export type OrbitCamApi = {
  getPosition: () => Vec3;
  getTarget: () => Vec3;
  setCamera: (pos: Vec3, target: Vec3) => void;
};

/** Sensibilités basses : petite webcam, gestes courts. */
const ORBIT_SENS = 1.1;
const PAN_SENS = 70;
const ZOOM_SENS = 4.5;
const MIN_DIST = 12;
const MAX_DIST = 2000;

function len(v: Vec3): number {
  return Math.hypot(v.x, v.y, v.z) || 1e-6;
}

function sub(a: Vec3, b: Vec3): Vec3 {
  return { x: a.x - b.x, y: a.y - b.y, z: a.z - b.z };
}

function add(a: Vec3, b: Vec3): Vec3 {
  return { x: a.x + b.x, y: a.y + b.y, z: a.z + b.z };
}

function scale(v: Vec3, s: number): Vec3 {
  return { x: v.x * s, y: v.y * s, z: v.z * s };
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return {
    x: a.y * b.z - a.z * b.y,
    y: a.z * b.x - a.x * b.z,
    z: a.x * b.y - a.y * b.x,
  };
}

function normalize(v: Vec3): Vec3 {
  const L = len(v);
  return { x: v.x / L, y: v.y / L, z: v.z / L };
}

function toSpherical(offset: Vec3): { r: number; theta: number; phi: number } {
  const r = len(offset);
  const phi = Math.acos(Math.min(1, Math.max(-1, offset.y / r)));
  const theta = Math.atan2(offset.x, offset.z);
  return { r, theta, phi };
}

function fromSpherical(r: number, theta: number, phi: number): Vec3 {
  const sp = Math.sin(phi);
  return {
    x: r * sp * Math.sin(theta),
    y: r * Math.cos(phi),
    z: r * sp * Math.cos(theta),
  };
}

function applyOrbit(api: OrbitCamApi, dx: number, dy: number) {
  const pos = api.getPosition();
  const target = api.getTarget();
  const offset = sub(pos, target);
  const { r, theta, phi } = toSpherical(offset);
  const newTheta = theta - dx * ORBIT_SENS;
  const newPhi = Math.min(
    Math.PI - 0.08,
    Math.max(0.08, phi + dy * ORBIT_SENS),
  );
  const next = add(target, fromSpherical(r, newTheta, newPhi));
  api.setCamera(next, target);
}

function applyPan(api: OrbitCamApi, dx: number, dy: number) {
  const pos = api.getPosition();
  const target = api.getTarget();
  const forward = normalize(sub(target, pos));
  const worldUp = { x: 0, y: 1, z: 0 };
  let right = cross(forward, worldUp);
  if (len(right) < 1e-4) {
    right = { x: 1, y: 0, z: 0 };
  } else {
    right = normalize(right);
  }
  const up = normalize(cross(right, forward));
  const dist = len(sub(pos, target));
  const sens = PAN_SENS * (dist / 200);
  const delta = add(scale(right, -dx * sens), scale(up, dy * sens));
  api.setCamera(add(pos, delta), add(target, delta));
}

function applyZoom(api: OrbitCamApi, dGap: number) {
  // dGap > 0 = index s'écartent → zoom in ; <0 = se rapprochent → dézoom
  const pos = api.getPosition();
  const target = api.getTarget();
  const offset = sub(pos, target);
  const dist = len(offset);
  const factor = 1 - dGap * ZOOM_SENS;
  const nextDist = Math.min(MAX_DIST, Math.max(MIN_DIST, dist * factor));
  const next = add(target, scale(normalize(offset), nextDist));
  api.setCamera(next, target);
}

/** Applique un frame geste à une caméra orbit générique (CAD / Three). */
export function applyHandOrbit(
  api: OrbitCamApi | null | undefined,
  frame: GestureFrame,
): void {
  if (!api || !frame.present) return;
  if (frame.mode === "zoom") {
    if (frame.dPinch !== 0) applyZoom(api, frame.dPinch);
    return;
  }
  if (frame.mode === "orbit") {
    if (frame.dx !== 0 || frame.dy !== 0) applyOrbit(api, frame.dx, frame.dy);
    return;
  }
  if (frame.mode === "pan") {
    if (frame.dx !== 0 || frame.dy !== 0) applyPan(api, frame.dx, frame.dy);
  }
}

function graphAsOrbit(graph: GraphCameraApi): OrbitCamApi {
  return {
    getPosition: () => {
      const p = graph.cameraPosition() as Vec3;
      return { x: p.x, y: p.y, z: p.z };
    },
    getTarget: () => {
      const t = graph.controls().target;
      return { x: t.x, y: t.y, z: t.z };
    },
    setCamera: (pos, target) => {
      const controls = graph.controls();
      controls.target.x = target.x;
      controls.target.y = target.y;
      controls.target.z = target.z;
      graph.cameraPosition(pos, target, 0);
      controls.update?.();
    },
  };
}

/** Applique un frame geste à la caméra 3d-force-graph. */
export function applyHandCamera(
  graph: GraphCameraApi | null | undefined,
  frame: GestureFrame,
): void {
  if (!graph) return;
  applyHandOrbit(graphAsOrbit(graph), frame);
}
