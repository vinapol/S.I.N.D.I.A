/**
 * Demande caméra (geste utilisateur) et messages d’échec visibles.
 * Le statut `denied` est émis ici : les hooks de tracking ne voient
 * un flux que si getUserMedia a réussi.
 */

export type CameraAccessStatus = "denied" | "error";

export type CameraAccessFailure = {
  status: CameraAccessStatus;
  message: string;
};

/** MediaPipe / DOM lancent parfois un Event au lieu d’une Error. */
export function formatTrackerError(err: unknown): string {
  if (err == null) return "Erreur inconnue";
  if (typeof err === "string" && err.trim()) return err.trim();
  if (err instanceof Error && err.message) return err.message;
  if (err instanceof DOMException) {
    return err.message || err.name || "DOMException";
  }
  if (typeof Event !== "undefined" && err instanceof Event) {
    const t = err.target as
      | (EventTarget & { error?: MediaError | null; src?: string })
      | null;
    const mediaErr = t && "error" in t ? t.error : null;
    if (mediaErr?.message) return mediaErr.message;
    if (mediaErr?.code) return `Erreur média (code ${mediaErr.code})`;
    return `Échec chargement (${err.type || "event"})`;
  }
  if (typeof err === "object") {
    const o = err as { message?: unknown; reason?: unknown; name?: unknown };
    if (typeof o.message === "string" && o.message.trim()) return o.message;
    if (typeof o.reason === "string" && o.reason.trim()) return o.reason;
    if (typeof o.name === "string" && o.name.trim()) return o.name;
  }
  try {
    const s = JSON.stringify(err);
    if (s && s !== "{}") return s.slice(0, 180);
  } catch {
    /* ignore */
  }
  return "Erreur tracking";
}

const DENIED_MESSAGE =
  "Permission caméra refusée. Autorise la caméra (cadenas du site → Caméra). Sous Tauri / Linux, relance l’application desktop : WebKit doit accepter le flux média.";

export function classifyCameraError(err: unknown): CameraAccessFailure {
  const name =
    err instanceof DOMException
      ? err.name
      : err instanceof Error
        ? err.name
        : "";
  const message = formatTrackerError(err);
  const blob = `${name} ${message}`.toLowerCase();
  const denied =
    name === "NotAllowedError" ||
    name === "PermissionDeniedError" ||
    name === "SecurityError" ||
    /notallowed|permission denied|permission refus|refusée|refus[eé]|denied|not allowed/.test(
      blob,
    );
  if (denied) {
    return { status: "denied", message: DENIED_MESSAGE };
  }
  if (
    name === "NotFoundError" ||
    name === "DevicesNotFoundError" ||
    /device not found|notfound|aucune webcam/.test(blob)
  ) {
    return { status: "error", message: "Aucune webcam détectée." };
  }
  if (
    name === "NotSupportedError" ||
    /not supported|non support|media stream/.test(blob)
  ) {
    return {
      status: "error",
      message:
        "Webcam indisponible dans cette vue (HTTPS, localhost, ou WebKit sans media stream).",
    };
  }
  if (/ne répond pas|timeout|timed out|délai/.test(blob)) {
    return {
      status: "error",
      message:
        "La caméra ne répond pas. Sous Tauri, le WebView n’a peut-être pas le droit d’ouvrir le flux.",
    };
  }
  return { status: "error", message: message || "Erreur caméra" };
}

function withTimeout(
  promise: Promise<MediaStream>,
  ms: number,
  label: string,
): Promise<MediaStream> {
  return new Promise<MediaStream>((resolve, reject) => {
    let settled = false;
    const timer = window.setTimeout(() => {
      settled = true;
      reject(new Error(label));
    }, ms);
    promise.then(
      (value) => {
        window.clearTimeout(timer);
        if (settled) {
          // Le délai a déjà répondu : la piste ne doit pas rester allumée.
          value.getTracks().forEach((track) => track.stop());
          return;
        }
        settled = true;
        resolve(value);
      },
      (err: unknown) => {
        window.clearTimeout(timer);
        if (settled) return;
        settled = true;
        reject(err);
      },
    );
  });
}

/**
 * getUserMedia au clic. Un refus ou un WebView muet ne reste pas silencieux :
 * la promesse échoue (timeout 10 s) et `classifyCameraError` distingue `denied`.
 */
export async function requestUserCamera(): Promise<MediaStream> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new DOMException(
      "Webcam non supportée par cette WebView",
      "NotSupportedError",
    );
  }
  const attempt = async () => {
    try {
      return await navigator.mediaDevices.getUserMedia({
        video: true,
        audio: false,
      });
    } catch (first) {
      const name = first instanceof DOMException ? first.name : "";
      if (
        name === "NotAllowedError" ||
        name === "PermissionDeniedError" ||
        name === "SecurityError"
      ) {
        throw first;
      }
      try {
        return await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: "user",
            width: { ideal: 640 },
            height: { ideal: 480 },
          },
          audio: false,
        });
      } catch {
        throw first;
      }
    }
  };
  return withTimeout(
    attempt(),
    10_000,
    "La caméra ne répond pas (permission en attente ou WebKit sans media stream).",
  );
}

/** Empreinte grossière : évite un setState quand les points n’ont pas bougé. */
export function landmarkKey(
  faces: Array<Array<{ x: number; y: number }>>,
): string {
  let s = "";
  for (const lm of faces) {
    const step = Math.max(1, Math.floor(lm.length / 12));
    for (let i = 0; i < lm.length; i += step) {
      const p = lm[i];
      if (!p) continue;
      s += `${p.x.toFixed(2)},${p.y.toFixed(2)};`;
    }
    s += "|";
  }
  return s;
}
