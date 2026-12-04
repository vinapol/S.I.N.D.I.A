/** Présence continue → faits mémoire (graphe métier), hors DigitalState. */

import { createFact } from "../../api/memory";
import { createInstance } from "../../api/relations";
import { DEFAULT_USER_ID } from "../identity";

const FACE_SET = "visage";
const PERSON_SET = "personne";
const PRESENCE_MIN_INTERVAL_MS = 60_000;

type PresenceKind = "present" | "absent";

type PresenceGate = {
  lastKind: PresenceKind | null;
  lastAt: number;
  lastElement: string | null;
};

const _gate: PresenceGate = {
  lastKind: null,
  lastAt: 0,
  lastElement: null,
};

/** Reset anti-spam (tests). */
export function resetPresenceGate(): void {
  _gate.lastKind = null;
  _gate.lastAt = 0;
  _gate.lastElement = null;
}

export function presenceWouldEmit(
  kind: PresenceKind,
  element: string,
  now = Date.now(),
): boolean {
  if (_gate.lastKind !== kind || _gate.lastElement !== element) {
    return true;
  }
  return now - _gate.lastAt >= PRESENCE_MIN_INTERVAL_MS;
}

/**
 * Écrit un fait daté present/absent + ré-assert ∈ visage/personne.
 * Anti-spam : changement d'état immédiat, sinon ≥ 60 s.
 */
export async function recordPresenceFact(opts: {
  present: boolean;
  name: string;
  element?: string;
  userId?: string;
  now?: number;
}): Promise<{ ok: boolean; skipped?: boolean; kind: PresenceKind }> {
  const userId = opts.userId || DEFAULT_USER_ID;
  const display = (opts.name || "personne").trim().slice(0, 48) || "personne";
  const element =
    opts.element ||
    display
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_|_$/g, "")
      .slice(0, 48) ||
    "personne";
  const kind: PresenceKind = opts.present ? "present" : "absent";
  const now = opts.now ?? Date.now();

  if (!presenceWouldEmit(kind, element, now)) {
    return { ok: true, skipped: true, kind };
  }

  _gate.lastKind = kind;
  _gate.lastAt = now;
  _gate.lastElement = element;

  try {
    await createInstance(element, FACE_SET, userId, null);
    await createInstance(element, PERSON_SET, userId, null);
  } catch {
    /* graphe best-effort */
  }

  const content = opts.present
    ? `${display} est present (camera)`
    : `${display} est absent (camera)`;
  const tags = [
    "presence",
    kind,
    "camera",
    FACE_SET,
    PERSON_SET,
    element,
  ];
  await createFact(content, tags, userId);
  return { ok: true, kind };
}
