import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import {
  FilesetResolver,
  HandLandmarker,
  type NormalizedLandmark,
} from "@mediapipe/tasks-vision";
import {
  formatTrackerError,
  landmarkKey,
} from "../cameraAccess";
import {
  createGestureFilter,
  sampleFromHands,
  type GestureFrame,
  type Landmark,
} from "./gestures";

export { formatTrackerError };

/** Assets locaux (public/vision-models) — évite CDN + collision proxy Vite `/mcp`. */
const WASM_BASE = `${import.meta.env.BASE_URL}vision-models/wasm`;
const MODEL_URL = `${import.meta.env.BASE_URL}vision-models/hand_landmarker.task`;

export type HandTrackerStatus =
  | "off"
  | "starting"
  | "running"
  | "denied"
  | "error";

type Opts = {
  enabled: boolean;
  /** Stream déjà obtenu via geste utilisateur (clic). */
  stream: MediaStream | null;
  /** Appelé chaque frame avec un geste (y compris idle). */
  onFrame?: (frame: GestureFrame) => void;
  videoRef: RefObject<HTMLVideoElement | null>;
};

function toLandmarks(raw: NormalizedLandmark[]): Landmark[] {
  return raw.map((p) => ({ x: p.x, y: p.y, z: p.z ?? 0 }));
}

/**
 * MediaPipe HandLandmarker sur un flux webcam déjà ouvert.
 * La permission caméra doit être demandée au clic (geste utilisateur).
 */
export function useHandTracker({ enabled, stream, onFrame, videoRef }: Opts) {
  const [status, setStatus] = useState<HandTrackerStatus>("off");
  const [error, setError] = useState<string | null>(null);
  const [gesture, setGesture] = useState<GestureFrame>({
    mode: "idle",
    dx: 0,
    dy: 0,
    dPinch: 0,
    pose: "unknown",
    present: false,
    hands: 0,
  });
  const [landmarks, setLandmarks] = useState<Landmark[][]>([]);

  const onFrameRef = useRef(onFrame);
  onFrameRef.current = onFrame;

  const landmarkerRef = useRef<HandLandmarker | null>(null);
  const rafRef = useRef<number | null>(null);
  const lastTsRef = useRef(0);
  const filterRef = useRef(createGestureFilter());
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;
  const publishedKeyRef = useRef("");

  const stopLoop = useCallback(() => {
    if (rafRef.current != null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    landmarkerRef.current?.close();
    landmarkerRef.current = null;
    filterRef.current = createGestureFilter();
    lastTsRef.current = 0;
    publishedKeyRef.current = "";
    setGesture({
      mode: "idle",
      dx: 0,
      dy: 0,
      dPinch: 0,
      pose: "unknown",
      present: false,
      hands: 0,
    });
    setLandmarks([]);
  }, []);

  useEffect(() => {
    if (!enabled || !stream) {
      stopLoop();
      const video = videoRef.current;
      if (video) video.srcObject = null;
      setStatus("off");
      setError(null);
      return;
    }

    let cancelled = false;

    async function start() {
      setStatus("starting");
      setError(null);

      const video = videoRef.current;
      if (!video) {
        setStatus("error");
        setError("Élément vidéo indisponible.");
        return;
      }
      const mediaStream = stream;
      if (!mediaStream) {
        setStatus("error");
        setError("Flux caméra absent.");
        return;
      }
      const liveTrack = mediaStream
        .getVideoTracks()
        .some((t) => t.readyState === "live");
      if (!liveTrack) {
        setStatus("denied");
        setError("Permission caméra refusée ou flux déjà coupé.");
        return;
      }

      try {
        video.srcObject = stream;
        video.playsInline = true;
        video.muted = true;
        // Attendre des frames réelles (sinon MediaPipe reste à 0 main).
        if (video.readyState < 2) {
          await new Promise<void>((resolve, reject) => {
            const onReady = () => {
              cleanup();
              resolve();
            };
            const onErr = (ev: Event) => {
              cleanup();
              reject(
                new Error(
                  formatTrackerError(ev) || "Flux vidéo indisponible",
                ),
              );
            };
            const cleanup = () => {
              video.removeEventListener("loadeddata", onReady);
              video.removeEventListener("error", onErr);
            };
            video.addEventListener("loadeddata", onReady, { once: true });
            video.addEventListener("error", onErr, { once: true });
            window.setTimeout(() => {
              cleanup();
              resolve();
            }, 2500);
          });
        }
        await video.play().catch(() => undefined);
        if (cancelled) return;

        // Préflight GET (pas HEAD : certains reverse-proxy / Vite répondent faux)
        const modelProbe = await fetch(MODEL_URL, {
          method: "GET",
          headers: { Range: "bytes=0-0" },
          cache: "force-cache",
        }).catch(() => null);
        if (modelProbe && !modelProbe.ok) {
          throw new Error(
            `Modèle mains introuvable (${modelProbe.status}) — ${MODEL_URL}`,
          );
        }

        const vision = await FilesetResolver.forVisionTasks(WASM_BASE);
        if (cancelled) return;

        const makeLandmarker = (delegate: "GPU" | "CPU") =>
          HandLandmarker.createFromOptions(vision, {
            baseOptions: {
              modelAssetPath: MODEL_URL,
              delegate,
            },
            runningMode: "VIDEO",
            numHands: 2,
            minHandDetectionConfidence: 0.25,
            minHandPresenceConfidence: 0.25,
            minTrackingConfidence: 0.25,
          });

        let landmarker: HandLandmarker;
        try {
          landmarker = await makeLandmarker("GPU");
        } catch (gpuErr) {
          try {
            landmarker = await makeLandmarker("CPU");
          } catch (cpuErr) {
            throw new Error(
              `MediaPipe mains: ${formatTrackerError(cpuErr)} (GPU: ${formatTrackerError(gpuErr)})`,
            );
          }
        }
        if (cancelled) {
          landmarker.close();
          return;
        }
        landmarkerRef.current = landmarker;

        setStatus("running");
        filterRef.current = createGestureFilter();
        const startedAt = performance.now();
        let consecutive = 0;
        let faultShown = false;

        const noteFault = (message: string, next: "error" | "denied") => {
          faultShown = true;
          setStatus(next);
          setError(message);
        };

        const loop = () => {
          if (cancelled || !enabledRef.current) return;
          let stop = false;
          try {
            const v = videoRef.current;
            const lm = landmarkerRef.current;
            const media =
              v?.srcObject instanceof MediaStream ? v.srcObject : null;
            const tracks = media?.getVideoTracks() ?? [];
            if (
              tracks.length === 0 ||
              tracks.every((t) => t.readyState === "ended")
            ) {
              noteFault("Permission caméra refusée ou flux coupé.", "denied");
              stop = true;
            } else if (v && lm && v.readyState >= 2 && v.videoWidth > 0) {
              const now = performance.now();
              if (now > lastTsRef.current) {
                lastTsRef.current = now;
                const result = lm.detectForVideo(v, now);
                const rawHands = result.landmarks ?? [];
                const hands = rawHands.map((h) => toLandmarks(h));
                const sample = sampleFromHands(hands);
                const frame = filterRef.current(sample);
                onFrameRef.current?.(frame);
                const key = `${frame.mode}|${frame.pose}|${frame.present ? 1 : 0}|${frame.hands}|${frame.dx.toFixed(3)}|${frame.dy.toFixed(3)}|${frame.dPinch.toFixed(3)}|${landmarkKey(hands)}`;
                if (key !== publishedKeyRef.current) {
                  publishedKeyRef.current = key;
                  setLandmarks(hands);
                  setGesture(frame);
                }
                if (faultShown) {
                  faultShown = false;
                  setStatus("running");
                  setError(null);
                }
                consecutive = 0;
              }
            } else if (
              v &&
              !faultShown &&
              performance.now() - startedAt > 4500 &&
              v.videoWidth === 0
            ) {
              noteFault(
                "Flux caméra vide — WebKit n’a pas ouvert la webcam (media stream).",
                "error",
              );
            }
          } catch (detectErr) {
            consecutive += 1;
            if (consecutive === 4 || (consecutive > 4 && consecutive % 15 === 0)) {
              noteFault(
                `Détection mains en échec (${consecutive}×) : ${formatTrackerError(detectErr)}`,
                "error",
              );
            }
          }
          if (!stop && !cancelled && enabledRef.current) {
            rafRef.current = requestAnimationFrame(loop);
          }
        };
        rafRef.current = requestAnimationFrame(loop);
      } catch (e) {
        if (cancelled) return;
        setStatus("error");
        setError(formatTrackerError(e));
        stopLoop();
      }
    }

    void start();

    return () => {
      cancelled = true;
      stopLoop();
      const video = videoRef.current;
      if (video) video.srcObject = null;
    };
  }, [enabled, stream, videoRef, stopLoop]);

  return { status, error, gesture, landmarks };
}
