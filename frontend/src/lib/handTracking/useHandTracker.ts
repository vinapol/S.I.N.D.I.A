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
  createGestureFilter,
  sampleFromHands,
  type GestureFrame,
  type Landmark,
} from "./gestures";

/** Assets locaux (public/mediapipe) — évite l’échec CDN « wasm fetching failed ». */
const WASM_BASE = `${import.meta.env.BASE_URL}mediapipe/wasm`;
const MODEL_URL = `${import.meta.env.BASE_URL}mediapipe/hand_landmarker.task`;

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

  const stopLoop = useCallback(() => {
    if (rafRef.current != null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    landmarkerRef.current?.close();
    landmarkerRef.current = null;
    filterRef.current = createGestureFilter();
    lastTsRef.current = 0;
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
            const onErr = () => {
              cleanup();
              reject(new Error("Flux vidéo indisponible"));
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
            minHandDetectionConfidence: 0.35,
            minHandPresenceConfidence: 0.35,
            minTrackingConfidence: 0.35,
          });

        let landmarker: HandLandmarker;
        try {
          landmarker = await makeLandmarker("GPU");
        } catch {
          landmarker = await makeLandmarker("CPU");
        }
        if (cancelled) {
          landmarker.close();
          return;
        }
        landmarkerRef.current = landmarker;

        setStatus("running");
        filterRef.current = createGestureFilter();

        const loop = () => {
          if (cancelled || !enabledRef.current) return;
          const v = videoRef.current;
          const lm = landmarkerRef.current;
          if (v && lm && v.readyState >= 2) {
            const now = performance.now();
            if (now > lastTsRef.current) {
              lastTsRef.current = now;
              const result = lm.detectForVideo(v, now);
              const rawHands = result.landmarks ?? [];
              const hands = rawHands.map((h) => toLandmarks(h));
              setLandmarks(hands);
              const sample = sampleFromHands(hands);
              const frame = filterRef.current(sample);
              setGesture(frame);
              onFrameRef.current?.(frame);
            }
          }
          rafRef.current = requestAnimationFrame(loop);
        };
        rafRef.current = requestAnimationFrame(loop);
      } catch (e) {
        if (cancelled) return;
        setStatus("error");
        setError(e instanceof Error ? e.message : String(e));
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
