import { useCallback, useEffect, useRef, useState } from "react";
import {
  formatTrackerError,
  useHandTracker,
  type HandTrackerStatus,
} from "../../lib/handTracking/useHandTracker";
import type { GestureFrame, GestureMode, Landmark } from "../../lib/handTracking/gestures";
import "./HandCameraOverlay.css";

const MODE_LABEL: Record<GestureMode, string> = {
  idle: "Idle",
  orbit: "Orbit",
  pan: "Pan",
  zoom: "Zoom",
};

const STATUS_HINT: Partial<Record<HandTrackerStatus, string>> = {
  starting: "Chargement du modèle…",
  denied: "Permission caméra refusée",
  error: "Erreur tracking",
};

const HAND_CONNECTIONS: Array<[number, number]> = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [0, 9], [9, 10], [10, 11], [11, 12],
  [0, 13], [13, 14], [14, 15], [15, 16],
  [0, 17], [17, 18], [18, 19], [19, 20],
  [5, 9], [9, 13], [13, 17],
];

type Props = {
  enabled: boolean;
  onToggle: (next: boolean) => void;
  onFrame?: (frame: GestureFrame) => void;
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

function drawLandmarks(
  canvas: HTMLCanvasElement,
  video: HTMLVideoElement,
  hands: Landmark[][],
) {
  const w = canvas.clientWidth || 168;
  const h = canvas.clientHeight || 118;
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.clearRect(0, 0, w, h);
  if (!hands.length || video.videoWidth < 2) return;

  for (const lm of hands) {
    ctx.strokeStyle = "rgba(127, 214, 168, 0.85)";
    ctx.lineWidth = 1.5;
    for (const [a, b] of HAND_CONNECTIONS) {
      const pa = lm[a];
      const pb = lm[b];
      if (!pa || !pb) continue;
      ctx.beginPath();
      ctx.moveTo((1 - pa.x) * w, pa.y * h);
      ctx.lineTo((1 - pb.x) * w, pb.y * h);
      ctx.stroke();
    }
    ctx.fillStyle = "rgba(127, 180, 255, 0.95)";
    for (const p of lm) {
      ctx.beginPath();
      ctx.arc((1 - p.x) * w, p.y * h, 2.2, 0, Math.PI * 2);
      ctx.fill();
    }
  }
}

export function HandCameraOverlay({ enabled, onToggle, onFrame }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [camError, setCamError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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
          "Caméra refusée — dans le navigateur : cadenas → Caméra → Autoriser, puis réessaie. Sous Tauri : relance make desktop (fix WebKit).",
        );
      } else if (name === "NotFoundError" || name === "DevicesNotFoundError") {
        setCamError("Aucune webcam détectée.");
      } else if (name === "NotSupportedError" || name === "SecurityError") {
        setCamError("Webcam indisponible (HTTPS ou localhost requis).");
      } else {
        setCamError(formatTrackerError(e));
      }
    } finally {
      setBusy(false);
    }
  }, [busy, enabled, onToggle, releaseStream]);

  const { status, error, gesture, landmarks } = useHandTracker({
    enabled: enabled && !!stream,
    stream,
    onFrame,
    videoRef,
  });

  useEffect(() => {
    const canvas = canvasRef.current;
    const video = videoRef.current;
    if (!canvas || !video || !enabled) return;
    drawLandmarks(canvas, video, landmarks);
  }, [landmarks, enabled, gesture.hands]);

  const hint = camError ?? error ?? STATUS_HINT[status] ?? null;

  return (
    <div className="hco">
      <button
        type="button"
        className={`hco-toggle${enabled ? " hco-toggle--on" : ""}`}
        onClick={() => void handleToggle()}
        aria-pressed={enabled}
        disabled={busy}
        title={
          enabled
            ? "Couper le tracking mains"
            : "Autoriser la webcam et commander la vue 3D"
        }
      >
        {busy ? "…" : "Mains"}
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
            className={`hco-mode hco-mode--${gesture.mode}`}
            data-present={gesture.present ? "1" : "0"}
          >
            {status === "starting"
              ? "Chargement…"
              : status === "error"
                ? "Erreur tracking"
                : gesture.present
                  ? `${MODE_LABEL[gesture.mode]} · ${gesture.hands} main${gesture.hands > 1 ? "s" : ""}`
                  : status === "running"
                    ? "Montre une main (paume face caméra)"
                    : "Pas de main"}
          </span>
          {enabled && hint ? (
            <span className="hco-hint" title={hint}>
              {hint}
            </span>
          ) : null}
        </div>
        <ul className="hco-legend" aria-hidden>
          <li>1 main paume → orbit</li>
          <li>1 main poing → pan</li>
          <li>2 index écartés → zoom</li>
          <li>2 index rapprochés → dézoom</li>
        </ul>
      </div>
    </div>
  );
}
