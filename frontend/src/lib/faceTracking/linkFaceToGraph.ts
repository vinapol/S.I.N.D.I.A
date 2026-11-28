/** Enregistrement visage → media_uri (observe) + graphe ∈ visages. */

import { createFact } from "../../api/memory";
import { createInstance, createSubset } from "../../api/relations";
import { DEFAULT_USER_ID } from "../identity";
import {
  enrollFace,
  type FaceLandmark,
  type FaceProfile,
} from "./faceSignature";

/** Noms canoniques (norm_symbol backend → singulier). */
const FACE_SET = "visage";
const PERSON_SET = "personne";

function slugName(name: string): string {
  return (
    name
      .trim()
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_|_$/g, "")
      .slice(0, 48) || "visage"
  );
}

/** Bounding box normalisée [0..1] depuis landmarks. */
export function faceBBox(landmarks: FaceLandmark[]): {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
} | null {
  if (!landmarks?.length) return null;
  let minX = 1;
  let minY = 1;
  let maxX = 0;
  let maxY = 0;
  for (const p of landmarks) {
    minX = Math.min(minX, p.x);
    minY = Math.min(minY, p.y);
    maxX = Math.max(maxX, p.x);
    maxY = Math.max(maxY, p.y);
  }
  const padX = (maxX - minX) * 0.25;
  const padY = (maxY - minY) * 0.35;
  return {
    x0: Math.max(0, minX - padX),
    y0: Math.max(0, minY - padY),
    x1: Math.min(1, maxX + padX),
    y1: Math.min(1, maxY + padY),
  };
}

/** Crop JPEG du visage depuis la vidéo. */
export async function captureFaceCrop(
  video: HTMLVideoElement,
  landmarks: FaceLandmark[],
): Promise<Blob | null> {
  const box = faceBBox(landmarks);
  if (!box || video.videoWidth < 2) return null;
  const vw = video.videoWidth;
  const vh = video.videoHeight;
  const sx = Math.floor(box.x0 * vw);
  const sy = Math.floor(box.y0 * vh);
  const sw = Math.max(8, Math.floor((box.x1 - box.x0) * vw));
  const sh = Math.max(8, Math.floor((box.y1 - box.y0) * vh));
  const canvas = document.createElement("canvas");
  canvas.width = sw;
  canvas.height = sh;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  ctx.drawImage(video, sx, sy, sw, sh, 0, 0, sw, sh);
  return new Promise((resolve) => {
    canvas.toBlob((b) => resolve(b), "image/jpeg", 0.88);
  });
}

async function uploadFaceObserve(
  blob: Blob,
  name: string,
  userId = DEFAULT_USER_ID,
): Promise<{ media_uri?: string; obs_id?: string }> {
  const fd = new FormData();
  fd.append("file", blob, `visage_${slugName(name)}.jpg`);
  fd.append("user_id", userId);
  fd.append("track_id", `face:${slugName(name)}`);
  fd.append("confiance", "0.85");
  fd.append("analyze", "false");
  const res = await fetch("/perception/vision/observe", {
    method: "POST",
    credentials: "include",
    body: fd,
  });
  if (!res.ok) throw new Error(`observe HTTP ${res.status}`);
  const data = await res.json();
  if (!data?.ok) throw new Error(data?.error || "observe échoué");
  return {
    media_uri: data.media_uri as string | undefined,
    obs_id: data.obs_id as string | undefined,
  };
}

export type LinkFaceResult = {
  profile: FaceProfile;
  media_uri?: string;
  element: string;
  set_name: string;
};

/**
 * Enregistre la signature locale + lie au graphe identité :
 *   element ∈ visage (media_uri)
 *   element ∈ personne (même media — rattache au profil existant)
 *   visage ⊆ personne
 *   fait mémoire (sans ∈ parasite HITL)
 */
export async function enrollFaceAndLinkGraph(opts: {
  name: string;
  signature: number[];
  video: HTMLVideoElement | null;
  landmarks: FaceLandmark[] | null;
  userId?: string;
}): Promise<LinkFaceResult> {
  const userId = opts.userId || DEFAULT_USER_ID;
  const display = opts.name.trim().slice(0, 48) || "inconnu";
  const element = slugName(display);

  let mediaUri: string | undefined;
  let obsId: string | undefined;
  if (opts.video && opts.landmarks?.length) {
    try {
      const blob = await captureFaceCrop(opts.video, opts.landmarks);
      if (blob) {
        const up = await uploadFaceObserve(blob, display, userId);
        mediaUri = up.media_uri;
        obsId = up.obs_id;
      }
    } catch {
      /* graphe sans media si upload KO */
    }
  }

  const profile = enrollFace(display, opts.signature, {
    media_uri: mediaUri,
    element,
    set_name: FACE_SET,
    obs_id: obsId,
  });

  await createInstance(element, FACE_SET, userId, mediaUri || null);
  await createInstance(element, PERSON_SET, userId, mediaUri || null);
  try {
    await createSubset(FACE_SET, PERSON_SET, userId);
  } catch {
    /* set déjà lié */
  }

  const tags = [
    "visage",
    "camera",
    "reconnaissance",
    FACE_SET,
    PERSON_SET,
    element,
  ];
  if (mediaUri) tags.push(`media:${mediaUri}`);
  if (obsId) tags.push(`obs:${obsId}`);
  // Phrase sans « est un(e) … » long → évite candidates ∈ pourries.
  await createFact(
    `${display} a un visage reconnu${mediaUri ? ` (${mediaUri})` : ""}`,
    tags,
    userId,
  );

  return {
    profile,
    media_uri: mediaUri,
    element,
    set_name: FACE_SET,
  };
}

/** Re-assert ∈ visages quand un profil connu est reconnu. */
export async function assertFaceSeen(opts: {
  profile: FaceProfile;
  video?: HTMLVideoElement | null;
  landmarks?: FaceLandmark[] | null;
  userId?: string;
}): Promise<void> {
  const userId = opts.userId || DEFAULT_USER_ID;
  const element = opts.profile.element || slugName(opts.profile.name);
  let mediaUri = opts.profile.media_uri;
  if (opts.video && opts.landmarks?.length) {
    try {
      const blob = await captureFaceCrop(opts.video, opts.landmarks);
      if (blob) {
        const up = await uploadFaceObserve(blob, opts.profile.name, userId);
        mediaUri = up.media_uri || mediaUri;
      }
    } catch {
      /* ignore */
    }
  }
  await createInstance(element, FACE_SET, userId, mediaUri || null);
  await createInstance(element, PERSON_SET, userId, mediaUri || null);
}
