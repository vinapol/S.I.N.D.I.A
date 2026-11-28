import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import {
  FaceLandmarker,
  FilesetResolver,
  type NormalizedLandmark,
} from "@mediapipe/tasks-vision";
import {
  faceSignatureFromLandmarks,
  matchFace,
  type FaceLandmark,
  type FaceMatch,
} from "./faceSignature";

/** Assets locaux (public/vision-models) — pas sous /mediapipe (collision proxy /mcp). */
const WASM_BASE = `${import.meta.env.BASE_URL}vision-models/wasm`;
const MODEL_URL = `${import.meta.env.BASE_URL}vision-models/face_landmarker.task`;

export type FaceTrackerStatus =
  | "off"
  | "starting"
  | "running"
  | "denied"
  | "error";

export type FaceFrame = {
  present: boolean;
  faces: number;
  signature: number[] | null;
  match: FaceMatch | null;
  landmarks: FaceLandmark[][];
};

type Opts = {
  enabled: boolean;
  stream: MediaStream | null;
  videoRef: RefObject<HTMLVideoElement | null>;
  onFrame?: (frame: FaceFrame) => void;
};

function toLm(raw: NormalizedLandmark[]): FaceLandmark[] {
  return raw.map((p) => ({ x: p.x, y: p.y, z: p.z ?? 0 }));
}

export function useFaceTracker({ enabled, stream, videoRef, onFrame }: Opts) {
  const [status, setStatus] = useState<FaceTrackerStatus>("off");
  const [error, setError] = useState<string | null>(null);
  const [frame, setFrame] = useState<FaceFrame>({
    present: false,
    faces: 0,
    signature: null,
    match: null,
    landmarks: [],
  });

  const onFrameRef = useRef(onFrame);
  onFrameRef.current = onFrame;
  const landmarkerRef = useRef<FaceLandmarker | null>(null);
  const rafRef = useRef<number | null>(null);
  const lastTsRef = useRef(0);
  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;
  const matchStableRef = useRef<{ name: string; hits: number } | null>(null);

  const stopLoop = useCallback(() => {
    if (rafRef.current != null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    landmarkerRef.current?.close();
    landmarkerRef.current = null;
    lastTsRef.current = 0;
    matchStableRef.current = null;
    setFrame({
      present: false,
      faces: 0,
      signature: null,
      match: null,
      landmarks: [],
    });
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
        if (video.readyState < 2) {
          await new Promise<void>((resolve) => {
            const done = () => resolve();
            video.addEventListener("loadeddata", done, { once: true });
            window.setTimeout(done, 2500);
          });
        }
        await video.play().catch(() => undefined);
        if (cancelled) return;

        const vision = await FilesetResolver.forVisionTasks(WASM_BASE);
        if (cancelled) return;

        const make = (delegate: "GPU" | "CPU") =>
          FaceLandmarker.createFromOptions(vision, {
            baseOptions: { modelAssetPath: MODEL_URL, delegate },
            runningMode: "VIDEO",
            numFaces: 2,
            minFaceDetectionConfidence: 0.4,
            minFacePresenceConfidence: 0.4,
            minTrackingConfidence: 0.4,
            outputFaceBlendshapes: false,
            outputFacialTransformationMatrixes: false,
          });

        let landmarker: FaceLandmarker;
        try {
          landmarker = await make("GPU");
        } catch {
          landmarker = await make("CPU");
        }
        if (cancelled) {
          landmarker.close();
          return;
        }
        landmarkerRef.current = landmarker;
        setStatus("running");

        const loop = () => {
          if (cancelled || !enabledRef.current) return;
          const v = videoRef.current;
          const lm = landmarkerRef.current;
          if (v && lm && v.readyState >= 2) {
            const now = performance.now();
            if (now > lastTsRef.current) {
              lastTsRef.current = now;
              const result = lm.detectForVideo(v, now);
              const raw = result.faceLandmarks ?? [];
              const landmarks = raw.map((f) => toLm(f));
              const primary = landmarks[0] || null;
              const signature = primary
                ? faceSignatureFromLandmarks(primary)
                : null;
              let match = signature ? matchFace(signature) : null;
              if (match) {
                const prev = matchStableRef.current;
                if (prev && prev.name === match.profile.name) {
                  prev.hits = Math.min(30, prev.hits + 1);
                } else {
                  matchStableRef.current = {
                    name: match.profile.name,
                    hits: 1,
                  };
                }
                if ((matchStableRef.current?.hits ?? 0) < 3) {
                  match = null;
                }
              } else {
                matchStableRef.current = null;
              }
              const next: FaceFrame = {
                present: landmarks.length > 0,
                faces: landmarks.length,
                signature,
                match,
                landmarks,
              };
              setFrame(next);
              onFrameRef.current?.(next);
            }
          }
          rafRef.current = requestAnimationFrame(loop);
        };
        rafRef.current = requestAnimationFrame(loop);
      } catch (e) {
        if (cancelled) return;
        setStatus("error");
        const { formatTrackerError } = await import(
          "../handTracking/useHandTracker"
        );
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

  return { status, error, frame };
}
