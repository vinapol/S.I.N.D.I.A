/** Landmarks MediaPipe Hands (21 points, coords normalisées 0–1). */

export type Landmark = { x: number; y: number; z: number };

export type HandPose = "open" | "fist" | "unknown";

/** Mode de contrôle graphe : 1 main = orbit/pan, 2 index = zoom. */
export type GestureMode = "idle" | "orbit" | "pan" | "zoom";

export type HandsSample = {
  /** Nombre de mains détectées (0–2). */
  count: number;
  x: number;
  y: number;
  pose: HandPose;
  /** Distance entre les deux bouts d’index (null si < 2 mains). */
  indexGap: number | null;
};

export type GestureFrame = {
  mode: GestureMode;
  /** Deltas lissés (miroir horizontal déjà appliqué côté x). */
  dx: number;
  dy: number;
  /**
   * Δécart index–index lissé :
   * >0 = index s'écartent → zoom ; <0 = se rapprochent → dézoom.
   */
  dPinch: number;
  pose: HandPose;
  present: boolean;
  hands: number;
};

const INDEX_TIP = 8;
const TIP_IDX = [4, 8, 12, 16, 20] as const;
const MCP_IDX = [5, 9, 13, 17] as const;

const OPEN_THRESH = 0.55;
const FIST_THRESH = 0.38;
const POS_DEADZONE = 0.008;
const GAP_DEADZONE = 0.006;
const EMA_POS = 0.28;
const EMA_GAP = 0.45;

function dist(a: Landmark, b: Landmark): number {
  const dx = a.x - b.x;
  const dy = a.y - b.y;
  return Math.hypot(dx, dy);
}

function palmCenter(lm: Landmark[]): Landmark {
  let x = lm[0].x;
  let y = lm[0].y;
  let z = lm[0].z;
  for (const i of MCP_IDX) {
    x += lm[i].x;
    y += lm[i].y;
    z += lm[i].z;
  }
  const n = 1 + MCP_IDX.length;
  return { x: x / n, y: y / n, z: z / n };
}

/** Empan approximatif = distance index-MCP ↔ pinky-MCP (+ wrist fallback). */
export function handScale(lm: Landmark[]): number {
  if (lm.length < 21) return 0;
  const span = dist(lm[5], lm[17]);
  const length = dist(lm[0], lm[9]);
  return Math.max(span, length * 0.85, 1e-4);
}

export function classifyPose(lm: Landmark[]): HandPose {
  if (lm.length < 21) return "unknown";
  const palm = palmCenter(lm);
  const scale = handScale(lm);
  let sum = 0;
  for (const i of TIP_IDX) {
    sum += dist(lm[i], palm) / scale;
  }
  const openness = sum / TIP_IDX.length;
  if (openness >= OPEN_THRESH) return "open";
  if (openness <= FIST_THRESH) return "fist";
  return "unknown";
}

function indexTip(lm: Landmark[]): Landmark {
  return lm[INDEX_TIP];
}

/** Distance écran entre deux bouts d’index (x déjà en coords MediaPipe). */
export function indexGap(a: Landmark[], b: Landmark[]): number {
  return dist(indexTip(a), indexTip(b));
}

/**
 * Agrège 0–2 mains. Main primaire = la plus à gauche à l’écran miroir
 * (souvent la dominante pour un droitier face cam).
 */
export function sampleFromHands(hands: Landmark[][]): HandsSample | null {
  const valid = hands.filter((h) => h.length >= 21);
  if (valid.length === 0) return null;

  // Miroir x : on trie pour une main primaire stable.
  const ranked = [...valid].sort(
    (a, b) => palmCenter(b).x - palmCenter(a).x,
  );
  const primary = ranked[0];
  const palm = palmCenter(primary);

  let gap: number | null = null;
  if (valid.length >= 2) {
    gap = indexGap(valid[0], valid[1]);
  }

  return {
    count: Math.min(2, valid.length),
    x: 1 - palm.x,
    y: palm.y,
    pose: classifyPose(primary),
    indexGap: gap,
  };
}

/** @deprecated alias — une seule main. */
export function sampleFromLandmarks(lm: Landmark[]): HandsSample | null {
  return sampleFromHands([lm]);
}

export function createGestureFilter() {
  let prev: HandsSample | null = null;
  let smDx = 0;
  let smDy = 0;
  let smGap = 0;

  return function next(sample: HandsSample | null): GestureFrame {
    if (!sample) {
      prev = null;
      smDx = 0;
      smDy = 0;
      smGap = 0;
      return {
        mode: "idle",
        dx: 0,
        dy: 0,
        dPinch: 0,
        pose: "unknown",
        present: false,
        hands: 0,
      };
    }

    if (!prev || prev.count !== sample.count) {
      // Changement 1↔2 mains : reset deltas pour éviter un saut.
      prev = sample;
      smDx = 0;
      smDy = 0;
      smGap = 0;
      return {
        mode: sample.count >= 2 ? "zoom" : "idle",
        dx: 0,
        dy: 0,
        dPinch: 0,
        pose: sample.pose,
        present: true,
        hands: sample.count,
      };
    }

    let rawDx = sample.x - prev.x;
    let rawDy = sample.y - prev.y;
    let rawGap = 0;
    if (sample.indexGap != null && prev.indexGap != null) {
      rawGap = sample.indexGap - prev.indexGap;
    }
    prev = sample;

    if (Math.abs(rawDx) < POS_DEADZONE) rawDx = 0;
    if (Math.abs(rawDy) < POS_DEADZONE) rawDy = 0;
    if (Math.abs(rawGap) < GAP_DEADZONE) rawGap = 0;

    smDx = EMA_POS * rawDx + (1 - EMA_POS) * smDx;
    smDy = EMA_POS * rawDy + (1 - EMA_POS) * smDy;
    smGap = EMA_GAP * rawGap + (1 - EMA_GAP) * smGap;

    let mode: GestureMode = "idle";
    if (sample.count >= 2) {
      mode = "zoom";
    } else if (sample.pose === "open") {
      mode = "orbit";
    } else if (sample.pose === "fist") {
      mode = "pan";
    }

    return {
      mode,
      dx: smDx,
      dy: smDy,
      dPinch: smGap,
      pose: sample.pose,
      present: true,
      hands: sample.count,
    };
  };
}
