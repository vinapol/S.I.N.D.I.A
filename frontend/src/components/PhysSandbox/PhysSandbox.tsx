import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  physCalibrate,
  physGetState,
  physPhoneSample,
  physPhoneStatus,
  physPredict,
  physReset,
  physScenes,
  physSimulate,
  physStep,
  type PhysBody,
  type PhysState,
} from "../../api/phys";
import "./PhysSandbox.css";

type DeviceMotionLike = {
  accelerationIncludingGravity?: { x: number | null; y: number | null; z: number | null };
  rotationRate?: { alpha: number | null; beta: number | null; gamma: number | null };
};

function drawState(ctx: CanvasRenderingContext2D, state: PhysState, w: number, h: number) {
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#0e1218";
  ctx.fillRect(0, 0, w, h);

  const bounds = state.bounds || { xmin: 0, xmax: 8, ymin: 0, ymax: 6 };
  const worldH = Math.max(0.1, bounds.ymax - bounds.ymin);
  const worldW = Math.max(0.1, bounds.xmax - bounds.xmin);
  const scale = Math.min(w / worldW, h / worldH) * 0.92;
  const ox = (w - worldW * scale) / 2 - bounds.xmin * scale;
  const oy = h - (h - worldH * scale) / 2 + bounds.ymin * scale;

  const toScreen = (x: number, y: number) => ({
    sx: ox + x * scale,
    sy: oy - y * scale,
  });

  // grid
  ctx.strokeStyle = "rgba(255,255,255,0.05)";
  ctx.lineWidth = 1;
  for (let gx = Math.floor(bounds.xmin); gx <= bounds.xmax; gx++) {
    const a = toScreen(gx, bounds.ymin);
    const b = toScreen(gx, bounds.ymax);
    ctx.beginPath();
    ctx.moveTo(a.sx, a.sy);
    ctx.lineTo(b.sx, b.sy);
    ctx.stroke();
  }

  for (const b of state.bodies || []) {
    drawBody(ctx, b, toScreen, scale);
  }

  ctx.fillStyle = "rgba(197,202,211,0.75)";
  ctx.font = "11px ui-monospace, monospace";
  ctx.fillText(
    `t=${(state.t ?? 0).toFixed(2)}s · ${state.scene || "?"} · g=${state.g ?? 9.81}`,
    10,
    16,
  );
}

function drawBody(
  ctx: CanvasRenderingContext2D,
  b: PhysBody,
  toScreen: (x: number, y: number) => { sx: number; sy: number },
  scale: number,
) {
  const { sx, sy } = toScreen(b.x, b.y);
  const falling = Boolean(b.falling);
  const grounded = Boolean(b.on_ground);
  if (b.static) {
    ctx.fillStyle = "rgba(90, 110, 140, 0.85)";
    ctx.strokeStyle = "rgba(160, 180, 210, 0.5)";
  } else if (falling) {
    ctx.fillStyle = "rgba(220, 90, 70, 0.9)";
    ctx.strokeStyle = "rgba(255, 180, 160, 0.8)";
  } else if (grounded) {
    ctx.fillStyle = "rgba(70, 170, 120, 0.9)";
    ctx.strokeStyle = "rgba(160, 230, 190, 0.8)";
  } else {
    ctx.fillStyle = "rgba(90, 150, 230, 0.9)";
    ctx.strokeStyle = "rgba(180, 210, 255, 0.8)";
  }

  ctx.beginPath();
  if (b.shape === "circle") {
    const r = (b.radius ?? 0.25) * scale;
    ctx.arc(sx, sy, r, 0, Math.PI * 2);
  } else {
    const bw = (b.w ?? 0.5) * scale;
    const bh = (b.h ?? 0.5) * scale;
    ctx.rect(sx - bw / 2, sy - bh / 2, bw, bh);
  }
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = "rgba(242,243,245,0.9)";
  ctx.font = "10px ui-sans-serif, system-ui";
  ctx.fillText(b.label || b.id, sx + 4, sy - 4);
}

type Props = {
  userId?: string;
};

export function PhysSandbox({ userId }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [state, setState] = useState<PhysState | null>(null);
  const [scenes, setScenes] = useState<Array<{ id: string; label: string }>>([]);
  const [scene, setScene] = useState("chute");
  const [playing, setPlaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState<string[]>([]);
  const [statusLine, setStatusLine] = useState("");
  const [phoneStreaming, setPhoneStreaming] = useState(false);
  const [phoneLine, setPhoneLine] = useState("");
  const playRef = useRef(false);
  playRef.current = playing;
  const phoneBufRef = useRef<
    Array<{ ax?: number; ay?: number; az?: number; gx?: number; gy?: number; gz?: number; ts: string }>
  >([]);
  const phoneStreamingRef = useRef(false);
  phoneStreamingRef.current = phoneStreaming;

  const pushLog = useCallback((line: string) => {
    setLog((prev) => [line, ...prev].slice(0, 40));
  }, []);

  const paint = useCallback((st: PhysState) => {
    const c = canvasRef.current;
    if (!c) return;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth;
    const h = c.clientHeight;
    if (c.width !== Math.floor(w * dpr) || c.height !== Math.floor(h * dpr)) {
      c.width = Math.floor(w * dpr);
      c.height = Math.floor(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    drawState(ctx, st, w, h);
  }, []);

  const refresh = useCallback(async () => {
    const res = await physGetState(userId);
    setState(res.state);
    paint(res.state);
    const cal = (res.status as { calibration?: { confidence?: number } } | undefined)
      ?.calibration;
    if (cal?.confidence != null) {
      setStatusLine(`confiance ${(cal.confidence * 100).toFixed(0)}%`);
    }
  }, [paint, userId]);

  useEffect(() => {
    void (async () => {
      try {
        const sc = await physScenes();
        setScenes(sc.scenes || []);
      } catch {
        /* ignore */
      }
      try {
        await refresh();
      } catch (e) {
        pushLog(`erreur chargement: ${e instanceof Error ? e.message : e}`);
      }
    })();
  }, [pushLog, refresh]);

  useEffect(() => {
    if (!playing) return;
    let cancelled = false;
    const loop = async () => {
      while (!cancelled && playRef.current) {
        try {
          const out = await physStep({ n: 2, userId });
          setState(out.state);
          paint(out.state);
          for (const ev of out.events || []) {
            const t = String(ev.type || "?");
            const a = String(ev.a || "");
            const b = ev.b ? `↔${ev.b}` : "";
            pushLog(`${t} ${a}${b}`);
          }
        } catch (e) {
          pushLog(`step: ${e instanceof Error ? e.message : e}`);
          setPlaying(false);
          break;
        }
        await new Promise((r) => setTimeout(r, 50));
      }
    };
    void loop();
    return () => {
      cancelled = true;
    };
  }, [playing, paint, pushLog, userId]);

  const onReset = async () => {
    setBusy(true);
    setPlaying(false);
    try {
      const out = await physReset(scene, userId);
      setState(out.state);
      paint(out.state);
      pushLog(`reset → ${scene}`);
    } catch (e) {
      pushLog(`reset: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(false);
    }
  };

  const onStep = async () => {
    setBusy(true);
    try {
      const out = await physStep({ n: 1, symbolize: true, userId });
      setState(out.state);
      paint(out.state);
      const nEv = (out.events || []).length;
      pushLog(`step t=${(out.state.t ?? 0).toFixed(2)} (${nEv} evt)`);
    } catch (e) {
      pushLog(`step: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(false);
    }
  };

  const onSimulate = async () => {
    setBusy(true);
    try {
      const out = await physSimulate({ n: 90, userId });
      const s = out.summary || {};
      pushLog(
        `simulate → falling=${JSON.stringify(s.falling)} grounded=${JSON.stringify(s.grounded)}`,
      );
    } catch (e) {
      pushLog(`sim: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(false);
    }
  };

  const onPredict = async () => {
    setBusy(true);
    try {
      const out = (await physPredict(userId, 60)) as {
        prediction?: { falling?: string[]; confidence?: number; grounded?: string[] };
      };
      const p = out.prediction || {};
      let phoneHint = "";
      try {
        const ph = await physPhoneStatus(userId, 1);
        const last = ph.last || {};
        if (last.tilt != null) {
          phoneHint = ` · phone tilt=${Number(last.tilt).toFixed(2)}`;
        }
      } catch {
        /* phone optionnel */
      }
      pushLog(
        `predict falling=${JSON.stringify(p.falling)} grounded=${JSON.stringify(p.grounded)} conf=${((p.confidence ?? 0) * 100).toFixed(0)}%${phoneHint}`,
      );
      setStatusLine(`prédiction conf ${((p.confidence ?? 0) * 100).toFixed(0)}%${phoneHint}`);
    } catch (e) {
      pushLog(`predict: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(false);
    }
  };

  const onCalibrate = async () => {
    setBusy(true);
    try {
      const out = (await physCalibrate(userId)) as {
        confidence?: number;
        ratio?: number;
        error?: string;
        n_checked?: number;
      };
      if (out.error) {
        pushLog(`calibrate: ${out.error}`);
      } else {
        pushLog(
          `calibrate ratio=${((out.ratio ?? 0) * 100).toFixed(0)}% → conf ${((out.confidence ?? 0) * 100).toFixed(0)}% (n=${out.n_checked ?? "?"})`,
        );
        setStatusLine(`confiance ${((out.confidence ?? 0) * 100).toFixed(0)}%`);
      }
    } catch (e) {
      pushLog(`calibrate: ${e instanceof Error ? e.message : e}`);
    } finally {
      setBusy(false);
    }
  };

  const flushPhoneBuf = useCallback(async () => {
    const batch = phoneBufRef.current.splice(0, phoneBufRef.current.length);
    if (!batch.length) return;
    try {
      const out = await physPhoneSample(batch, { userId, symbolize: true });
      const last = out.last || {};
      const tilt =
        last.tilt != null && Number.isFinite(Number(last.tilt))
          ? Number(last.tilt).toFixed(2)
          : "?";
      setPhoneLine(`IMU n=${out.n_total ?? "?"} tilt=${tilt}`);
      pushLog(`phone +${out.n_added ?? batch.length} → tilt=${tilt}`);
    } catch (e) {
      pushLog(`phone: ${e instanceof Error ? e.message : e}`);
      setPhoneStreaming(false);
    }
  }, [pushLog, userId]);

  useEffect(() => {
    if (!phoneStreaming) return;
    const DM = (window as unknown as { DeviceMotionEvent?: typeof DeviceMotionEvent })
      .DeviceMotionEvent;
    if (!DM) {
      pushLog("phone: DeviceMotion indisponible (HTTPS / appareil)");
      setPhoneStreaming(false);
      return;
    }

    let cancelled = false;
    const onMotion = (ev: Event) => {
      const e = ev as DeviceMotionEvent & DeviceMotionLike;
      const g = e.accelerationIncludingGravity;
      const r = e.rotationRate;
      phoneBufRef.current.push({
        ax: g?.x ?? undefined,
        ay: g?.y ?? undefined,
        az: g?.z ?? undefined,
        gx: r?.alpha ?? undefined,
        gy: r?.beta ?? undefined,
        gz: r?.gamma ?? undefined,
        ts: new Date().toISOString(),
      });
      if (phoneBufRef.current.length > 40) {
        phoneBufRef.current.splice(0, phoneBufRef.current.length - 40);
      }
    };

    const start = async () => {
      const anyDM = DM as unknown as {
        requestPermission?: () => Promise<PermissionState | "granted" | "denied">;
      };
      if (typeof anyDM.requestPermission === "function") {
        try {
          const perm = await anyDM.requestPermission();
          if (perm !== "granted") {
            pushLog("phone: permission motion refusée");
            setPhoneStreaming(false);
            return;
          }
        } catch (e) {
          pushLog(`phone permission: ${e instanceof Error ? e.message : e}`);
          setPhoneStreaming(false);
          return;
        }
      }
      if (cancelled) return;
      window.addEventListener("devicemotion", onMotion);
    };
    void start();

    const flushId = window.setInterval(() => {
      if (!phoneStreamingRef.current || cancelled) return;
      void flushPhoneBuf();
    }, 1500);

    return () => {
      cancelled = true;
      window.removeEventListener("devicemotion", onMotion);
      window.clearInterval(flushId);
      void flushPhoneBuf();
    };
  }, [phoneStreaming, flushPhoneBuf, pushLog]);

  const onPhoneToggle = () => {
    setPhoneStreaming((v) => !v);
    if (!phoneStreaming) {
      pushLog("phone IMU: démarrage…");
    } else {
      pushLog("phone IMU: stop");
      setPhoneLine("");
    }
  };

  const desc = useMemo(
    () => state?.meta?.description || "Sandbox mécanique 2D déterministe",
    [state],
  );

  return (
    <section className="phys-sandbox" aria-label="Sandbox physique">
      <header className="phys-sandbox-head">
        <strong>Physique · sandbox</strong>
        <span className="phys-sandbox-desc">{desc}</span>
        {statusLine ? <span className="phys-sandbox-status">{statusLine}</span> : null}
        {phoneLine ? <span className="phys-sandbox-phone">{phoneLine}</span> : null}
      </header>
      <div className="phys-sandbox-toolbar">
        <select
          value={scene}
          onChange={(e) => setScene(e.target.value)}
          disabled={busy || playing}
          aria-label="Scène"
        >
          {(scenes.length
            ? scenes
            : [
                { id: "chute", label: "Chute" },
                { id: "plan_incline", label: "Plan incliné" },
                { id: "deux_boules", label: "Deux boules" },
              ]
          ).map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </select>
        <button type="button" onClick={() => void onReset()} disabled={busy}>
          Reset
        </button>
        <button type="button" onClick={() => void onStep()} disabled={busy || playing}>
          Step
        </button>
        <button
          type="button"
          onClick={() => setPlaying((p) => !p)}
          disabled={busy}
        >
          {playing ? "Pause" : "Play"}
        </button>
        <button type="button" onClick={() => void onSimulate()} disabled={busy || playing}>
          Simulate
        </button>
        <button type="button" onClick={() => void onPredict()} disabled={busy || playing}>
          Predict
        </button>
        <button type="button" onClick={() => void onCalibrate()} disabled={busy || playing}>
          Calibrate
        </button>
        <button
          type="button"
          onClick={onPhoneToggle}
          disabled={busy}
          aria-pressed={phoneStreaming}
        >
          {phoneStreaming ? "Phone IMU ON" : "Phone IMU"}
        </button>
      </div>
      <div className="phys-sandbox-body">
        <canvas ref={canvasRef} className="phys-sandbox-canvas" />
        <ul className="phys-sandbox-log" aria-label="Journal événements">
          {log.length === 0 ? <li className="muted">pas d’événement</li> : null}
          {log.map((line, i) => (
            <li key={`${i}-${line.slice(0, 12)}`}>{line}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
