/** Signature géométrique légère à partir des landmarks MediaPipe Face. */

export type FaceLandmark = { x: number; y: number; z?: number };

export type FaceProfile = {
  id: string;
  name: string;
  signature: number[];
  created_at: string;
  samples: number;
  /** Ancrage graphe / vision (comme images caméra). */
  media_uri?: string;
  element?: string;
  set_name?: string;
  obs_id?: string;
};

const STORAGE_KEY = "sindia_face_profiles_v1";

/** Indices stables (Face Mesh) : yeux / nez / bouche / ovale. */
const KEY_IDX = [
  1, 33, 133, 362, 263, 61, 291, 13, 14, 10, 152, 234, 454,
] as const;

function dist(a: FaceLandmark, b: FaceLandmark): number {
  const dx = a.x - b.x;
  const dy = a.y - b.y;
  return Math.hypot(dx, dy);
}

/** Vecteur normalisé de distances relatives (indépendant échelle / position). */
export function faceSignatureFromLandmarks(
  landmarks: FaceLandmark[],
): number[] | null {
  if (!landmarks || landmarks.length < 100) return null;
  const pts = KEY_IDX.map((i) => landmarks[i]).filter(Boolean);
  if (pts.length < KEY_IDX.length) return null;
  const leftEye = landmarks[33];
  const rightEye = landmarks[263];
  const scale = dist(leftEye, rightEye) || 1e-6;
  const ref = landmarks[1]; // nez
  const sig: number[] = [];
  for (let i = 0; i < pts.length; i++) {
    for (let j = i + 1; j < pts.length; j++) {
      sig.push(dist(pts[i], pts[j]) / scale);
    }
    sig.push((pts[i].x - ref.x) / scale);
    sig.push((pts[i].y - ref.y) / scale);
  }
  const norm = Math.hypot(...sig) || 1;
  return sig.map((v) => v / norm);
}

export function signatureDistance(a: number[], b: number[]): number {
  const n = Math.min(a.length, b.length);
  if (n === 0) return 1;
  let sum = 0;
  for (let i = 0; i < n; i++) {
    const d = a[i] - b[i];
    sum += d * d;
  }
  return Math.sqrt(sum / n);
}

export function loadFaceProfiles(): FaceProfile[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const data = JSON.parse(raw);
    return Array.isArray(data) ? (data as FaceProfile[]) : [];
  } catch {
    return [];
  }
}

function saveFaceProfiles(list: FaceProfile[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(list.slice(0, 32)));
}

export function enrollFace(
  name: string,
  signature: number[],
  meta?: {
    media_uri?: string;
    element?: string;
    set_name?: string;
    obs_id?: string;
  },
): FaceProfile {
  const clean = name.trim().slice(0, 48) || "inconnu";
  const list = loadFaceProfiles();
  const existing = list.find(
    (p) => p.name.toLowerCase() === clean.toLowerCase(),
  );
  if (existing) {
    const n = existing.samples;
    existing.signature = existing.signature.map((v, i) =>
      (v * n + (signature[i] ?? v)) / (n + 1),
    );
    existing.samples = n + 1;
    if (meta?.media_uri) existing.media_uri = meta.media_uri;
    if (meta?.element) existing.element = meta.element;
    if (meta?.set_name) existing.set_name = meta.set_name;
    if (meta?.obs_id) existing.obs_id = meta.obs_id;
    saveFaceProfiles(list);
    return existing;
  }
  const profile: FaceProfile = {
    id: `face-${Date.now().toString(36)}`,
    name: clean,
    signature,
    created_at: new Date().toISOString(),
    samples: 1,
    media_uri: meta?.media_uri,
    element: meta?.element,
    set_name: meta?.set_name,
    obs_id: meta?.obs_id,
  };
  list.unshift(profile);
  saveFaceProfiles(list);
  return profile;
}

export function deleteFaceProfile(id: string) {
  saveFaceProfiles(loadFaceProfiles().filter((p) => p.id !== id));
}

export type FaceMatch = {
  profile: FaceProfile;
  score: number; // 0..1 (1 = parfait)
  distance: number;
};

/** Seuil empirique sur distance normalisée. */
const MATCH_MAX_DIST = 0.085;

export function matchFace(signature: number[]): FaceMatch | null {
  const list = loadFaceProfiles();
  if (!list.length) return null;
  let best: FaceMatch | null = null;
  for (const profile of list) {
    const distance = signatureDistance(signature, profile.signature);
    if (distance > MATCH_MAX_DIST) continue;
    const score = Math.max(0, 1 - distance / MATCH_MAX_DIST);
    if (!best || score > best.score) {
      best = { profile, score, distance };
    }
  }
  return best;
}
