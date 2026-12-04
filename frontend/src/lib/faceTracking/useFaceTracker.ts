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
import { formatTrackerError, landmarkKey } from "../cameraAccess";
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
  const publishedKeyRef = useRef("");

  const stopLoop = useCallback(() => {
    if (rafRef.current != null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    landmarkerRef.current?.close();
    landmarkerRef.current = null;
    lastTsRef.current = 0;
    matchStableRef.current = null;
    publishedKeyRef.current = "";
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
                onFrameRef.current?.(next);
                const key = `${next.present ? 1 : 0}|${next.faces}|${next.match?.profile.name ?? ""}|${(next.match?.score ?? 0).toFixed(2)}|${landmarkKey(next.landmarks)}`;
                if (key !== publishedKeyRef.current) {
                  publishedKeyRef.current = key;
                  setFrame(next);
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
                `Détection visage en échec (${consecutive}×) : ${formatTrackerError(detectErr)}`,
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

  return { status, error, frame };
}
