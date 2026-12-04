import { useCallback, useEffect, useRef, useState } from "react";
import { useFaceTracker } from "../../lib/faceTracking/useFaceTracker";
import {
  deleteFaceProfile,
  loadFaceProfiles,
  type FaceProfile,
} from "../../lib/faceTracking/faceSignature";
import {
  assertFaceSeen,
  enrollFaceAndLinkGraph,
} from "../../lib/faceTracking/linkFaceToGraph";
import { recordPresenceFact } from "../../lib/faceTracking/presenceFacts";
import { isVoiceOn, speakText } from "../../api/voice";
import "./HandCameraOverlay.css";

/** Contours face mesh (sous-ensemble tesselation). */
const FACE_OVAL: number[] = [
  10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378,
  400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21,
  54, 103, 67, 109, 10,
];

type Props = {
  enabled: boolean;
  onToggle: (next: boolean) => void;
  /** Après lien graphe (refresh mémoire). */
  onGraphLinked?: () => void;
};

async function requestCamera(): Promise<MediaStream> {
  if (!navigator.mediaDevices?.getUserMedia) {
    throw new DOMException("Webcam non supportée", "NotSupportedError");
  }
  try {
    return await navigator.mediaDevices.getUserMedia({
      video: true,
      audio: false,
    });
  } catch (first) {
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
}

function drawFaces(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  faces: Array<Array<{ x: number; y: number }>>,
  label: string | null,
) {
  for (const lm of faces) {
    ctx.strokeStyle = "rgba(255, 196, 120, 0.9)";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    let started = false;
    for (const idx of FACE_OVAL) {
      const p = lm[idx];
      if (!p) continue;
      const x = (1 - p.x) * w;
      const y = p.y * h;
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.fillStyle = "rgba(127, 180, 255, 0.95)";
    for (const idx of [33, 263, 1, 61, 291]) {
      const p = lm[idx];
      if (!p) continue;
      ctx.beginPath();
      ctx.arc((1 - p.x) * w, p.y * h, 2.4, 0, Math.PI * 2);
      ctx.fill();
    }
    if (label) {
      const tip = lm[10];
      if (tip) {
        ctx.fillStyle = "rgba(255, 220, 160, 0.95)";
        ctx.font = "600 11px system-ui, sans-serif";
        ctx.fillText(label, (1 - tip.x) * w - 20, tip.y * h - 8);
      }
    }
  }
}

export function FaceCameraOverlay({
  enabled,
  onToggle,
  onGraphLinked,
}: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [camError, setCamError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [profiles, setProfiles] = useState<FaceProfile[]>(() =>
    loadFaceProfiles(),
  );
  const [enrollName, setEnrollName] = useState("");
  const [enrollBusy, setEnrollBusy] = useState(false);
  const [enrollHint, setEnrollHint] = useState<string | null>(null);
  const lastGreetedRef = useRef<string | null>(null);
  const onGraphLinkedRef = useRef(onGraphLinked);
  onGraphLinkedRef.current = onGraphLinked;

  const releaseStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    setStream(null);
  }, []);

  const handleToggle = useCallback(async () => {
    if (busy) return;

    if (enabled) {
      releaseStream();
      setCamError(null);
      onToggle(false);
      return;
    }

    setBusy(true);
    setCamError(null);
    try {
      const s = await requestCamera();
      streamRef.current = s;
      setStream(s);
      onToggle(true);
    } catch (e) {
      releaseStream();
      onToggle(false);
      const name = e instanceof DOMException ? e.name : "";
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        setCamError(
          "Caméra refusée — cadenas → Caméra → Autoriser. Sous Tauri : relance make desktop.",
        );
      } else if (name === "NotFoundError" || name === "DevicesNotFoundError") {
        setCamError("Aucune webcam détectée.");
      } else if (name === "NotSupportedError" || name === "SecurityError") {
        setCamError("Webcam indisponible (HTTPS ou localhost requis).");
      } else {
        setCamError(e instanceof Error ? e.message : String(e));
      }
    } finally {
      setBusy(false);
    }
  }, [busy, enabled, onToggle, releaseStream]);

  const { status, error, frame } = useFaceTracker({
    enabled: enabled && !!stream,
    stream,
    videoRef,
  });

  useEffect(() => {
    if (!enabled || !frame.match) {
      if (!frame.present) lastGreetedRef.current = null;
      return;
    }
    const name = frame.match.profile.name;
    if (lastGreetedRef.current === name) return;
    lastGreetedRef.current = name;
    if (isVoiceOn()) {
      void speakText(`Bonjour ${name}.`);
    }
    void assertFaceSeen({
      profile: frame.match.profile,
      video: videoRef.current,
      landmarks: frame.landmarks[0] || null,
    })
      .then(() => onGraphLinkedRef.current?.())
      .catch(() => undefined);
  }, [enabled, frame.match, frame.present, frame.landmarks]);

  // Présence continue : faits present/absent (anti-spam), hors DigitalState
  useEffect(() => {
    if (!enabled) return;
    if (frame.present && frame.match) {
      const p = frame.match.profile;
      void recordPresenceFact({
        present: true,
        name: p.name,
        element: p.element,
      }).catch(() => undefined);
      return;
    }
    if (!frame.present && lastGreetedRef.current) {
      const name = lastGreetedRef.current;
      void recordPresenceFact({ present: false, name }).catch(() => undefined);
    }
  }, [enabled, frame.present, frame.match]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const video = videoRef.current;
    if (!canvas || !video || !enabled) return;
    const w = canvas.clientWidth || 168;
    const h = canvas.clientHeight || 118;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, w, h);
    if (video.videoWidth < 2) return;
    const label = frame.match
      ? `${frame.match.profile.name} ${Math.round(frame.match.score * 100)}%`
      : frame.present
        ? "Visage"
        : null;
    drawFaces(ctx, w, h, frame.landmarks, label);
  }, [
    enabled,
    frame.landmarks,
    frame.match,
    frame.present,
  ]);

  const hint =
    camError ??
    error ??
    (status === "starting"
      ? "Chargement visage…"
      : status === "error"
        ? "Erreur visage"
        : null);

  const onEnroll = async () => {
    if (!frame.signature || enrollBusy) return;
    const name = enrollName.trim() || "utilisateur";
    setEnrollBusy(true);
    setEnrollHint(null);
    try {
      const linked = await enrollFaceAndLinkGraph({
        name,
        signature: frame.signature,
        video: videoRef.current,
        landmarks: frame.landmarks[0] || null,
      });
      setProfiles(loadFaceProfiles());
      setEnrollName("");
      setEnrollHint(
        linked.media_uri
          ? `${name} ∈ visage · personne (photo liée)`
          : `${name} ∈ visage · personne`,
      );
      onGraphLinkedRef.current?.();
      if (isVoiceOn()) void speakText(`${name} enregistré dans le graphe.`);
    } catch (e) {
      setEnrollHint(e instanceof Error ? e.message : String(e));
    } finally {
      setEnrollBusy(false);
    }
  };

  return (
    <div className="hco hco--face">
      <button
        type="button"
        className={`hco-toggle${enabled ? " hco-toggle--on" : ""}`}
        onClick={() => void handleToggle()}
        aria-pressed={enabled}
        disabled={busy}
        title="Reconnaissance faciale → graphe (∈ visage / personne)"
      >
        {busy ? "…" : "Visage"}
      </button>

      {hint && !enabled ? (
        <p className="hco-banner-error">{hint}</p>
      ) : null}

      <div className={`hco-panel${enabled ? "" : " hco-panel--hidden"}`}>
        <div className="hco-video-wrap">
          <video
            ref={videoRef}
            className="hco-video"
            playsInline
            muted
            autoPlay
          />
          <canvas ref={canvasRef} className="hco-skel" aria-hidden />
        </div>
        <div className="hco-meta">
          <span
            className="hco-mode hco-mode--face"
            data-present={frame.present ? "1" : "0"}
          >
            {status === "starting"
              ? "Chargement…"
              : frame.match
                ? `${frame.match.profile.name} · ${Math.round(frame.match.score * 100)}%`
                : frame.present
                  ? "Visage inconnu — enregistre-toi"
                  : "Place ton visage face caméra"}
          </span>
          {enabled && hint ? <span className="hco-hint">{hint}</span> : null}
        </div>
        <div className="hco-face-tools">
          <div className="hco-enroll">
            <input
              value={enrollName}
              onChange={(e) => setEnrollName(e.target.value)}
              placeholder="Ton prénom"
              disabled={!frame.signature || enrollBusy}
            />
            <button
              type="button"
              disabled={!frame.signature || enrollBusy}
              onClick={() => void onEnroll()}
              title="Enregistrer + lier au graphe (∈ visage / personne)"
            >
              {enrollBusy ? "…" : "Enregistrer"}
            </button>
          </div>
          {enrollHint ? <p className="hco-face-hint">{enrollHint}</p> : null}
          {profiles.length > 0 ? (
            <ul className="hco-profiles">
              {profiles.map((p) => (
                <li key={p.id}>
                  <span>
                    {p.name}
                    <small>
                      {" "}
                      · {p.samples}×
                      {p.media_uri ? " · ∈" : ""}
                    </small>
                  </span>
                  <button
                    type="button"
                    className="hco-del"
                    title={`Oublier ${p.name}`}
                    onClick={() => {
                      deleteFaceProfile(p.id);
                      setProfiles(loadFaceProfiles());
                    }}
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="hco-face-hint">
              Aucun profil — regarde la caméra puis « Enregistrer » (→ ∈
              visage / personne).
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
