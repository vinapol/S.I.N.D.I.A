import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import type { useMemory } from "../../hooks/useMemory";
import {
  deleteMesh,
  depthCaptureDemo,
  exportMeshCopy,
  importMeshPath,
  isTauri,
  listMeshes,
  openMeshDialog,
  openPhotosDirDialog,
  photoStart,
  photoTick,
  readMeshBytes,
  saveMeshDialog,
  type MeshMeta,
  type PhotoJob,
} from "../../lib/desktop";
import { createInstance } from "../../api/relations";
import { createFact } from "../../api/memory";
import { isVoiceOn, setVoiceOn, speakText } from "../../api/voice";
import { useWakeWord } from "../../hooks/useWakeWord";
import { HandCameraOverlay } from "../HandTracking/HandCameraOverlay";
import type { GestureFrame } from "../../lib/handTracking/gestures";
import {
  MeshViewer,
  bufferToStlAscii,
  formatMm,
  type AtelierFace,
  type FacePick,
  type MeshViewerApi,
} from "./MeshViewer";
import type { BBoxInfo } from "./meshMath";
import "./PartsPanel.css";
import { DEFAULT_USER_ID } from "../../lib/identity";

type Mem = ReturnType<typeof useMemory>;

type Props = {
  mem?: Mem;
};

type LocalMesh = {
  meta: MeshMeta;
  buffer: ArrayBuffer;
  ext: string;
};

function extOf(nameOrPath: string): string {
  const m = nameOrPath.toLowerCase().match(/\.([a-z0-9]+)$/);
  return m?.[1] ?? "stl";
}

function ToolBtn({
  label,
  title,
  icon,
  onClick,
  disabled,
  pressed,
}: {
  label: string;
  title: string;
  icon: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  pressed?: boolean;
}) {
  return (
    <button
      type="button"
      className={`p3d-tool${pressed ? " p3d-tool--on" : ""}`}
      title={title}
      aria-label={title}
      aria-pressed={pressed}
      disabled={disabled}
      onClick={onClick}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}

function IconImport() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M12 3v10" />
      <path d="m8 9 4 4 4-4" />
      <path d="M5 17v2a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-2" />
    </svg>
  );
}
function IconCube() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M12 3 20 7.5v9L12 21 4 16.5v-9L12 3Z" />
      <path d="M12 12 20 7.5M12 12v9M12 12 4 7.5" />
    </svg>
  );
}
function IconExport() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M12 15V5" />
      <path d="m8 9 4-4 4 4" />
      <path d="M5 17v2a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-2" />
    </svg>
  );
}
function IconBracket() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M5 19V7a2 2 0 0 1 2-2h12" />
      <path d="M5 19h10" />
    </svg>
  );
}
function IconDepth() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <circle cx="12" cy="12" r="3" />
      <path d="M4 12h4M16 12h4M12 4v4M12 16v4" />
      <circle cx="12" cy="12" r="8" strokeDasharray="2 3" />
    </svg>
  );
}
function IconPhotos() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <rect x="3" y="6" width="18" height="14" rx="2" />
      <circle cx="12" cy="13" r="3.5" />
      <path d="M8 6 9.5 3.5h5L16 6" />
    </svg>
  );
}
function IconMeasure() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M4 20 20 4" />
      <path d="M8 20h-4v-4M16 4h4v4" />
      <path d="m10 14 1.5-1.5M13 11l1.5-1.5" />
    </svg>
  );
}
function IconFace() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M5 7 12 3l7 4v10l-7 4-7-4V7Z" />
      <path d="M12 3v18M5 7l7 4 7-4" />
    </svg>
  );
}
function IconGraph() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <circle cx="6" cy="12" r="2.5" />
      <circle cx="18" cy="6" r="2.5" />
      <circle cx="18" cy="18" r="2.5" />
      <path d="M8.2 11.2 15.5 7.2M8.2 12.8l7.3 4" />
    </svg>
  );
}
function IconTrash() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M4 7h16" />
      <path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
      <path d="M6 7l1 13a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-13" />
      <path d="M10 11v6M14 11v6" />
    </svg>
  );
}
function IconRefresh() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M20 12a8 8 0 1 1-2.2-5.5" />
      <path d="M20 4v5h-5" />
    </svg>
  );
}
function IconExtrude() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M4 14h10v6H4z" />
      <path d="M8 14V6l4-3 4 3v8" />
    </svg>
  );
}
function IconBevel() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M4 20V8l4-4h12v16H4Z" />
      <path d="M8 8h12" />
    </svg>
  );
}
function IconHole() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <rect x="4" y="6" width="16" height="12" rx="1.5" />
      <circle cx="12" cy="12" r="3.5" />
    </svg>
  );
}
function IconInset() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <rect x="4" y="5" width="16" height="14" rx="1.5" />
      <rect x="7" y="8" width="10" height="8" rx="1" />
    </svg>
  );
}
function IconUndo() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M9 14H4v-5" />
      <path d="M4 9a8 8 0 1 1 2.2 5.5" />
    </svg>
  );
}
function IconCylinder() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <ellipse cx="12" cy="6" rx="7" ry="3" />
      <path d="M5 6v12c0 1.7 3.1 3 7 3s7-1.3 7-3V6" />
    </svg>
  );
}
function IconSphere() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <circle cx="12" cy="12" r="8" />
      <ellipse cx="12" cy="12" rx="3.5" ry="8" />
      <path d="M4.5 12h15" />
    </svg>
  );
}
function IconCone() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <path d="M12 3 20 19H4L12 3Z" />
      <ellipse cx="12" cy="19" rx="8" ry="2.2" />
    </svg>
  );
}
function IconTorus() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden>
      <ellipse cx="12" cy="12" rx="8" ry="4.5" />
      <ellipse cx="12" cy="12" rx="4" ry="2.2" />
    </svg>
  );
}

type PrimKind =
  | "box"
  | "cylinder"
  | "sphere"
  | "cone"
  | "torus"
  | "wedge"
  | "bracket";

const PRIM_DEFAULTS: Record<
  PrimKind,
  { label: string; body: Record<string, number | string> }
> = {
  box: { label: "Cube / plaque", body: { sx: 80, sy: 40, sz: 10 } },
  cylinder: { label: "Cylindre", body: { diameter: 20, height: 30 } },
  sphere: { label: "Sphère", body: { radius: 15 } },
  cone: { label: "Cône", body: { radius1: 15, radius2: 0, height: 30 } },
  torus: { label: "Tore", body: { radius_major: 20, radius_minor: 4 } },
  wedge: { label: "Coin", body: { sx: 40, sy: 25, sz: 15 } },
  bracket: {
    label: "Équerre",
    body: { width: 40, depth: 25, height: 20, thickness: 3 },
  },
};

export function PartsPanel({ mem }: Props) {
  const desktop = isTauri();
  const [meshes, setMeshes] = useState<MeshMeta[]>([]);
  const [active, setActive] = useState<LocalMesh | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bbox, setBbox] = useState<BBoxInfo | null>(null);
  const [distance, setDistance] = useState<number | null>(null);
  const [measureMode, setMeasureMode] = useState(false);
  const [faceSelectMode, setFaceSelectMode] = useState(true);
  const [pieceName, setPieceName] = useState("");
  const [photoJob, setPhotoJob] = useState<PhotoJob | null>(null);
  const [statusHint, setStatusHint] = useState<string | null>(null);
  const [handsOn, setHandsOn] = useState(false);
  const [consigne, setConsigne] = useState("");
  const [consigneBusy, setConsigneBusy] = useState(false);
  const [consigneReply, setConsigneReply] = useState<string | null>(null);
  const [voice, setVoice] = useState(isVoiceOn);
  const [speaking, setSpeaking] = useState(false);
  const [partId, setPartId] = useState<string | null>(null);
  const [opsCount, setOpsCount] = useState(0);
  const [opsList, setOpsList] = useState<Array<Record<string, unknown>>>([]);
  const [face, setFace] = useState<AtelierFace>("top");
  const [facePick, setFacePick] = useState<FacePick | null>(null);
  const [primKind, setPrimKind] = useState<PrimKind>("box");
  const [primParams, setPrimParams] = useState<Record<string, number>>({
    sx: 80,
    sy: 40,
    sz: 10,
    diameter: 20,
    height: 30,
    radius: 15,
    radius1: 15,
    radius2: 0,
    radius_major: 20,
    radius_minor: 4,
    width: 40,
    depth: 25,
    thickness: 3,
  });
  const viewerApiRef = useRef<MeshViewerApi | null>(null);
  const consigneRef = useRef<HTMLInputElement>(null);
  const runConsigneRef = useRef<(msg: string) => Promise<void>>(async () => {});
  /** Face cliquée synchronisée (évite consigne / Extrude sur une face périmée). */
  const faceRef = useRef<AtelierFace>(face);
  const facePickRef = useRef<FacePick | null>(null);
  faceRef.current = face;
  facePickRef.current = facePick;

  useEffect(() => {
    function sync(e: Event) {
      const detail = (e as CustomEvent<boolean>).detail;
      if (typeof detail === "boolean") setVoice(detail);
      else setVoice(isVoiceOn());
    }
    window.addEventListener("sindia-voice", sync);
    return () => window.removeEventListener("sindia-voice", sync);
  }, []);

  const speakReply = useCallback(async (text: string) => {
    if (!isVoiceOn() || !text.trim()) return;
    setSpeaking(true);
    try {
      await speakText(text);
    } catch {
      /* TTS optionnel */
    } finally {
      setSpeaking(false);
    }
  }, []);

  const wake = useWakeWord({
    paused: consigneBusy || speaking || busy,
    onCommand: (text) => {
      const cmd = text.trim();
      if (!cmd) return;
      setConsigne(cmd);
      void runConsigneRef.current(cmd);
    },
  });

  const onFacePick = useCallback((pick: FacePick) => {
    faceRef.current = pick.face;
    facePickRef.current = pick;
    setFacePick(pick);
    setFace(pick.face);
    setStatusHint(
      `Face ${pick.face} · clic (${pick.uv.x.toFixed(1)}, ${pick.uv.y.toFixed(1)}) mm`,
    );
  }, []);

  const onHandFrame = useCallback((frame: GestureFrame) => {
    viewerApiRef.current?.applyHand(frame);
  }, []);

  const refreshList = useCallback(async () => {
    try {
      setMeshes(await listMeshes());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    void refreshList();
  }, [refreshList]);

  async function refreshAtelierOps(pid: string) {
    try {
      const part = await cadFetch(
        `/cad/atelier/part/${encodeURIComponent(pid)}`,
      );
      const pops = Array.isArray(part?.part?.ops)
        ? (part.part.ops as Array<Record<string, unknown>>)
        : Array.isArray(part?.ops)
          ? (part.ops as Array<Record<string, unknown>>)
          : [];
      if (pops.length) {
        setOpsList(pops);
        setOpsCount(pops.length);
        return pops.length;
      }
    } catch {
      /* liste / meta seule */
    }
    return 0;
  }

  async function loadMeta(
    meta: MeshMeta,
    opts?: { preserveOps?: boolean },
  ) {
    setBusy(true);
    setError(null);
    try {
      const bytes = await readMeshBytes(meta.id);
      const buf = bytes.buffer.slice(
        bytes.byteOffset,
        bytes.byteOffset + bytes.byteLength,
      ) as ArrayBuffer;
      setActive({ meta, buffer: buf, ext: extOf(meta.path) });
      setPieceName(meta.name.replace(/\.[^.]+$/, ""));
      setDistance(null);
      const isAtelier =
        meta.source === "atelier" ||
        Boolean((meta as MeshMeta & { atelier?: boolean }).atelier);
      if (isAtelier) {
        setPartId(meta.id);
        if (!opts?.preserveOps) {
          const ops = Array.isArray(meta.ops)
            ? (meta.ops as Array<Record<string, unknown>>)
            : [];
          if (ops.length > 0) {
            setOpsList(ops);
            setOpsCount(ops.length);
          }
          // Toujours resync depuis le doc atelier (liste mesh souvent incomplète).
          const n = await refreshAtelierOps(meta.id);
          if (!n && ops.length === 0) {
            setOpsList([]);
            setOpsCount(1);
          }
        }
      } else {
        setPartId(null);
        setOpsList([]);
        setOpsCount(0);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onImportDesktop() {
    setBusy(true);
    setError(null);
    try {
      const path = await openMeshDialog();
      if (!path) return;
      const meta = await importMeshPath(path);
      await refreshList();
      await loadMeta(meta);
      setStatusHint(`Importé : ${meta.name}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onImportBrowser(file: File) {
    setBusy(true);
    setError(null);
    try {
      const buf = await file.arrayBuffer();
      const ext = extOf(file.name);
      const meta: MeshMeta = {
        id: `browser-${Date.now()}`,
        name: file.name,
        path: file.name,
        source: "browser",
        created_at: new Date().toISOString(),
        bytes: buf.byteLength,
      };
      setActive({ meta, buffer: buf, ext });
      setPieceName(file.name.replace(/\.[^.]+$/, ""));
      setStatusHint(`Chargé (navigateur) : ${file.name}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onLoadExample() {
    setBusy(true);
    setError(null);
    try {
      const url = `${import.meta.env.BASE_URL}meshes/exemple_equerre.stl`;
      const res = await fetch(url);
      if (!res.ok) throw new Error(`Exemple introuvable (${res.status})`);
      const buf = await res.arrayBuffer();
      const meta: MeshMeta = {
        id: "exemple-equerre",
        name: "exemple_equerre.stl",
        path: url,
        source: "exemple",
        created_at: new Date().toISOString(),
        bytes: buf.byteLength,
      };
      setActive({ meta, buffer: buf, ext: "stl" });
      setPieceName("exemple_equerre");
      setDistance(null);
      setStatusHint("Pièce exemple : équerre 40×25×20 mm (STL)");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function loadMeshFromApiMeta(
    mesh: MeshMeta,
    opts?: { preserveOps?: boolean },
  ) {
    await refreshList();
    try {
      await loadMeta(mesh, opts);
      return;
    } catch {
      /* retry via liste */
    }
    try {
      const listed = await listMeshes();
      const hit = listed.find((m) => m.id === mesh.id) || listed[0];
      if (hit) {
        await loadMeta(
          {
            ...hit,
            ops: mesh.ops ?? hit.ops,
            atelier: true,
            source: hit.source || "atelier",
          },
          opts,
        );
        return;
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return;
    }
    setStatusHint(`Mesh généré : ${mesh.name || mesh.id} — clique-le dans la liste`);
  }

  async function applyAtelierResult(data: {
    ok?: boolean;
    error?: string;
    reply?: string;
    mesh?: MeshMeta;
    part?: { id?: string; ops?: unknown[] };
    element?: string;
    set_name?: string;
    media_uri?: string;
  }) {
    if (!data?.ok) throw new Error(data?.error || "échec atelier");
    if (data.part?.id) setPartId(data.part.id);
    const nextOps = Array.isArray(data.part?.ops)
      ? (data.part!.ops as Array<Record<string, unknown>>)
      : Array.isArray((data as { ops?: unknown }).ops)
        ? ((data as { ops: Array<Record<string, unknown>> }).ops)
        : null;
    if (nextOps) {
      setOpsList(nextOps);
      setOpsCount(nextOps.length);
    } else if (data.part?.id || data.mesh?.id) {
      await refreshAtelierOps(String(data.part?.id || data.mesh?.id));
    }
    setStatusHint(data.reply || "Atelier OK");
    setFacePick(null);
    setFaceSelectMode(true);
    setMeasureMode(false);
    if (data.mesh) {
      await loadMeshFromApiMeta(
        {
          ...data.mesh,
          ops: nextOps ?? data.mesh.ops,
          atelier: true,
          source: data.mesh.source || "atelier",
        },
        { preserveOps: Boolean(nextOps?.length) },
      );
    }
    if (data.element) {
      try {
        await createInstance(
          data.element,
          data.set_name || "pieces_3d",
          DEFAULT_USER_ID,
          data.media_uri,
        );
        await mem?.refresh?.();
      } catch {
        /* graphe optionnel */
      }
    }
  }

  function selectPrim(kind: PrimKind) {
    setPrimKind(kind);
    const d = PRIM_DEFAULTS[kind].body;
    setPrimParams((prev) => {
      const next = { ...prev };
      for (const [k, v] of Object.entries(d)) {
        if (typeof v === "number") next[k] = v;
      }
      return next;
    });
  }

  async function cadFetch(url: string, init?: RequestInit) {
    const res = await fetch(url, {
      ...init,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers || {}),
      },
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 || data?.auth_required) {
      throw new Error("Non authentifié — reconnecte-toi (login SINDIA), puis réessaie.");
    }
    if (!res.ok || data?.ok === false) {
      throw new Error(
        (typeof data?.detail === "string" && data.detail) ||
          data?.error ||
          `HTTP ${res.status}`,
      );
    }
    return data;
  }

  async function onAtelierNew(
    kind?: PrimKind,
    overrides?: Record<string, number | string>,
    opts?: { fromConsigne?: boolean },
  ) {
    const k = (overrides?.kind as PrimKind | undefined) || kind || primKind;
    setPrimKind(k);
    setBusy(true);
    setError(null);
    try {
      const defaults = PRIM_DEFAULTS[k].body;
      const payload: Record<string, string | number> = {
        name: pieceName || `${k}_atelier`,
        kind: k,
      };
      // Consigne : uniquement les dims explicitement extraites (+ défauts primitive).
      // Boutons UI : garde les champs du panneau (primParams).
      const fromConsigne = Boolean(opts?.fromConsigne);
      for (const key of Object.keys(defaults)) {
        const v = fromConsigne
          ? (overrides?.[key] ?? defaults[key])
          : (overrides?.[key] ?? primParams[key] ?? defaults[key]);
        if (typeof v === "number" || typeof v === "string") payload[key] = v;
      }
      if (overrides) {
        for (const [key, v] of Object.entries(overrides)) {
          if (key === "kind") continue;
          payload[key] = v;
        }
      }
      const data = await cadFetch("/cad/atelier/new", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      await applyAtelierResult(data);
      await refreshList();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      throw e;
    } finally {
      setBusy(false);
    }
  }

  async function onAtelierOp(
    op: string,
    extra: Record<string, unknown> = {},
  ) {
    if (!partId && !active?.meta.id && op !== "pad") {
      setError("Crée d’abord une forme de base (Cube, Cylindre…).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const activeFace = faceRef.current;
      const pick = facePickRef.current;
      const data = await cadFetch("/cad/atelier/op", {
        method: "POST",
        body: JSON.stringify({
          part_id: partId || active?.meta.id,
          op,
          face: (extra.face as string | undefined) || activeFace,
          ...(pick && (op === "hole" || op === "vissage" || op === "pocket")
            ? { x: pick.uv.x, y: pick.uv.y }
            : {}),
          ...extra,
        }),
      });
      await applyAtelierResult(data);
      await refreshList();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      throw e;
    } finally {
      setBusy(false);
    }
  }

  async function onAtelierUndo() {
    if (!partId && !active?.meta.id) return;
    setBusy(true);
    setError(null);
    try {
      const data = await cadFetch("/cad/atelier/undo", {
        method: "POST",
        body: JSON.stringify({ part_id: partId || active?.meta.id }),
      });
      await applyAtelierResult(data);
      await refreshList();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      throw e;
    } finally {
      setBusy(false);
    }
  }

  async function onSketchRect() {
    await onAtelierOp("sketch", {
      face,
      entities: [{ type: "rect", sx: 30, sy: 20 }],
    });
  }

  async function onSketchCircle() {
    await onAtelierOp("sketch", {
      face,
      entities: [{ type: "circle", radius: 8 }],
    });
  }

  async function onPad() {
    await onAtelierOp("pad", { distance: 10, face });
  }

  async function onCutProfile() {
    await onAtelierOp("cut", { depth: 4, face });
  }

  async function onBooleanCut() {
    await onAtelierOp("boolean_cut", {
      tool: "cylinder",
      radius: 5,
      height: 40,
      x: 20,
      y: 0,
      z: 0,
    });
  }

  async function onBooleanUnion() {
    await onAtelierOp("boolean_union", {
      tool: "box",
      sx: 15,
      sy: 15,
      sz: 15,
      x: 30,
      y: 0,
      z: 0,
    });
  }

  async function onTruncateOps(keep: number) {
    const pid = partId || active?.meta.id;
    if (!pid) return;
    setBusy(true);
    setError(null);
    try {
      const data = await cadFetch("/cad/atelier/set_ops", {
        method: "POST",
        body: JSON.stringify({ part_id: pid, keep }),
      });
      await applyAtelierResult(data);
      await refreshList();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onExportStep() {
    const pid = partId || active?.meta.id;
    if (!pid) return;
    setBusy(true);
    setError(null);
    try {
      const data = await cadFetch("/cad/atelier/export_step", {
        method: "POST",
        body: JSON.stringify({ part_id: pid }),
      });
      const url = `/cad/atelier/part/${encodeURIComponent(pid)}/step`;
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(pieceName || "piece").replace(/\s+/g, "_")}.step`;
      a.click();
      setStatusHint(
        (typeof data.reply === "string" && data.reply) || `STEP : ${url}`,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onCadMake(kind: PrimKind) {
    selectPrim(kind);
    try {
      await onAtelierNew(kind);
    } catch {
      /* erreur déjà affichée */
    }
  }

  async function onDepthDemo() {
    if (!desktop) {
      setError("Capture profondeur disponible en app desktop (Tauri).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const meta = await depthCaptureDemo(pieceName || "depth_demo");
      await refreshList();
      await loadMeta(meta);
      setStatusHint(
        "Capture profondeur (démo) — brancher RealSense plus tard (source=depth_demo).",
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onPhotoStart() {
    if (!desktop) {
      setError("Photogrammétrie disponible en app desktop (Tauri).");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const dir = await openPhotosDirDialog();
      if (!dir) return;
      let job = await photoStart(dir);
      setPhotoJob(job);
      setStatusHint("Photogrammétrie démarrée (pipeline démo → COLMAP ensuite).");
      while (job.status === "running") {
        await new Promise((r) => setTimeout(r, 400));
        job = await photoTick(job.id);
        setPhotoJob({ ...job });
      }
      if (job.status === "done" && job.mesh_id) {
        await refreshList();
        const meta = (await listMeshes()).find((m) => m.id === job.mesh_id);
        if (meta) await loadMeta(meta);
        setStatusHint("Photogrammétrie terminée (mesh démo).");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onLinkGraph() {
    if (!active) return;
    const name = (pieceName || active.meta.name).trim() || "piece";
    setBusy(true);
    setError(null);
    try {
      const uri = active.meta.path.startsWith("/")
        ? `file://${active.meta.path}`
        : active.meta.path;
      await createInstance(name, "pieces_3d", DEFAULT_USER_ID, uri);
      const dims = bbox
        ? ` bbox=${formatMm(bbox.size.x)}×${formatMm(bbox.size.y)}×${formatMm(bbox.size.z)}`
        : "";
      await createFact(
        `${name} est une pièce 3D (source=${active.meta.source}, mesh=${uri}${dims})`,
        ["piece_3d", "mesh", active.meta.source],
      );
      await mem?.refresh?.();
      setStatusHint(`Lié au graphe : ${name} ∈ pieces_3d`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onDeleteMesh(meta?: MeshMeta) {
    const target = meta ?? active?.meta;
    if (!target) return;
    if (target.id.startsWith("browser-") || target.source === "exemple") {
      if (active?.meta.id === target.id) setActive(null);
      setStatusHint(`Retiré de la vue : ${target.name}`);
      return;
    }
    if (!window.confirm(`Supprimer « ${target.name} » ?`)) return;
    setBusy(true);
    setError(null);
    try {
      await deleteMesh(target.id);
      if (active?.meta.id === target.id) setActive(null);
      await refreshList();
      setStatusHint(`Supprimé : ${target.name}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function runConsigne(raw: string) {
    const msg = raw.trim();
    if (!msg || consigneBusy) return;
    setConsigneBusy(true);
    setConsigneReply(null);
    setError(null);
    try {
      // Face cliquée (ref sync) — pas l’état React éventuellement en retard.
      const activeFace = faceRef.current;
      const data = await cadFetch("/cad/atelier/consigne", {
        method: "POST",
        body: JSON.stringify({
          message: msg,
          user_id: DEFAULT_USER_ID,
          part_id: partId || active?.meta.id || null,
          face: activeFace,
          name: pieceName || null,
        }),
      });
      await applyAtelierResult(data);
      const spoken =
        (typeof data.reply === "string" && data.reply) ||
        "Consigne CAD appliquée.";
      setConsigneReply(spoken);
      setConsigne("");
      await speakReply(spoken);
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : String(err);
      setError(errMsg);
      await speakReply(errMsg);
    } finally {
      setConsigneBusy(false);
      consigneRef.current?.focus();
    }
  }
  runConsigneRef.current = runConsigne;

  async function onConsigne(e: FormEvent) {
    e.preventDefault();
    await runConsigne(consigne);
  }

  async function onExportStl() {
    if (!active) return;
    setBusy(true);
    setError(null);
    try {
      if (desktop && active.meta.source !== "browser") {
        const dest = await saveMeshDialog(
          `${(pieceName || "piece").replace(/\s+/g, "_")}.stl`,
        );
        if (!dest) return;
        if (extOf(active.meta.path) === "stl") {
          await exportMeshCopy(active.meta.id, dest);
        } else {
          const ascii = await bufferToStlAscii(active.buffer, active.ext);
          if (!ascii) throw new Error("Export STL impossible pour ce format");
          // Via copy path: write through temporary import not available —
          // fall back to browser download when conversion needed.
          const blob = new Blob([ascii], { type: "model/stl" });
          const a = document.createElement("a");
          a.href = URL.createObjectURL(blob);
          a.download = dest.split(/[/\\]/).pop() || "piece.stl";
          a.click();
          URL.revokeObjectURL(a.href);
        }
        setStatusHint(`Export STL : ${dest}`);
      } else {
        const ascii = await bufferToStlAscii(active.buffer, active.ext);
        if (!ascii) throw new Error("Export STL impossible");
        const blob = new Blob([ascii], { type: "model/stl" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `${(pieceName || "piece").replace(/\s+/g, "_")}.stl`;
        a.click();
        URL.revokeObjectURL(a.href);
        setStatusHint("Export STL téléchargé");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="p3d">
      <div className="p3d-toolbar" role="toolbar" aria-label="Outils pièces 3D">
        <div className="p3d-tool-group" role="group" aria-label="Fichier">
          {desktop ? (
            <ToolBtn
              label="Importer"
              title="Importer un mesh OBJ / STL / PLY"
              disabled={busy}
              onClick={() => void onImportDesktop()}
              icon={<IconImport />}
            />
          ) : (
            <label
              className={`p3d-tool${busy ? " p3d-tool--disabled" : ""}`}
              title="Importer un mesh OBJ / STL / PLY"
            >
              <IconImport />
              <span>Importer</span>
              <input
                type="file"
                accept=".obj,.stl,.ply"
                hidden
                disabled={busy}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void onImportBrowser(f);
                  e.target.value = "";
                }}
              />
            </label>
          )}
          <ToolBtn
            label="Exemple"
            title="Charger la pièce exemple (équerre)"
            disabled={busy}
            onClick={() => void onLoadExample()}
            icon={<IconCube />}
          />
          <ToolBtn
            label="Export STL"
            title="Exporter la pièce en STL"
            disabled={busy || !active}
            onClick={() => void onExportStl()}
            icon={<IconExport />}
          />
          <ToolBtn
            label="STEP"
            title="Exporter STEP (B-rep)"
            disabled={busy || (!partId && !active)}
            onClick={() => void onExportStep()}
            icon={<IconExport />}
          />
          <ToolBtn
            label="Supprimer"
            title="Supprimer la pièce sélectionnée"
            disabled={busy || !active}
            onClick={() => void onDeleteMesh()}
            icon={<IconTrash />}
          />
          <ToolBtn
            label="Rafraîchir"
            title="Recharger la liste des pièces"
            disabled={busy}
            onClick={() => void refreshList()}
            icon={<IconRefresh />}
          />
        </div>

        <div className="p3d-tool-sep" aria-hidden />

        <div className="p3d-tool-group" role="group" aria-label="Formes de base">
          <ToolBtn
            label="Cube"
            title="Boîte / plaque (params à gauche)"
            disabled={busy}
            pressed={primKind === "box"}
            onClick={() => void onCadMake("box")}
            icon={<IconCube />}
          />
          <ToolBtn
            label="Cylindre"
            title="Cylindre"
            disabled={busy}
            pressed={primKind === "cylinder"}
            onClick={() => void onCadMake("cylinder")}
            icon={<IconCylinder />}
          />
          <ToolBtn
            label="Sphère"
            title="Sphère"
            disabled={busy}
            pressed={primKind === "sphere"}
            onClick={() => void onCadMake("sphere")}
            icon={<IconSphere />}
          />
          <ToolBtn
            label="Cône"
            title="Cône / tronc de cône"
            disabled={busy}
            pressed={primKind === "cone"}
            onClick={() => void onCadMake("cone")}
            icon={<IconCone />}
          />
          <ToolBtn
            label="Tore"
            title="Tore"
            disabled={busy}
            pressed={primKind === "torus"}
            onClick={() => void onCadMake("torus")}
            icon={<IconTorus />}
          />
          <ToolBtn
            label="Équerre"
            title="Équerre L"
            disabled={busy}
            pressed={primKind === "bracket"}
            onClick={() => void onCadMake("bracket")}
            icon={<IconBracket />}
          />
        </div>

        <div className="p3d-tool-sep" aria-hidden />

        <div className="p3d-tool-group" role="group" aria-label="Modelage">
          <ToolBtn
            label="Esquisse□"
            title="Esquisse rectangle 30×20 sur la face"
            disabled={busy || (!partId && !active)}
            onClick={() => void onSketchRect()}
            icon={<IconExtrude />}
          />
          <ToolBtn
            label="Esquisse○"
            title="Esquisse cercle Ø16 sur la face"
            disabled={busy || (!partId && !active)}
            onClick={() => void onSketchCircle()}
            icon={<IconHole />}
          />
          <ToolBtn
            label="Pad"
            title="Extruder l’esquisse (pad)"
            disabled={busy || (!partId && !active)}
            onClick={() => void onPad()}
            icon={<IconExtrude />}
          />
          <ToolBtn
            label="Cut"
            title="Découper avec l’esquisse (cut)"
            disabled={busy || (!partId && !active)}
            onClick={() => void onCutProfile()}
            icon={<IconInset />}
          />
          <ToolBtn
            label="Extrude"
            title="Push/pull du profil de la face"
            disabled={busy || (!partId && !active)}
            onClick={() => void onAtelierOp("extrude", { distance: 5 })}
            icon={<IconExtrude />}
          />
          <ToolBtn
            label="Bool−"
            title="Booléen soustraction (cylindre outil)"
            disabled={busy || (!partId && !active)}
            onClick={() => void onBooleanCut()}
            icon={<IconHole />}
          />
          <ToolBtn
            label="Bool+"
            title="Booléen union (boîte outil)"
            disabled={busy || (!partId && !active)}
            onClick={() => void onBooleanUnion()}
            icon={<IconCube />}
          />
          <ToolBtn
            label="Bevel"
            title="Fillet / arrondi des arêtes de la face"
            disabled={busy || (!partId && !active)}
            onClick={() => void onAtelierOp("fillet", { radius: 1.5 })}
            icon={<IconBevel />}
          />
          <ToolBtn
            label="Vissage"
            title="Trou de passage (Ø4 mm) sur la face"
            disabled={busy || (!partId && !active)}
            onClick={() => void onAtelierOp("hole", { diameter: 4 })}
            icon={<IconHole />}
          />
          <ToolBtn
            label="Inset"
            title="Poche / inset (fraisage) sur la face"
            disabled={busy || (!partId && !active)}
            onClick={() => void onAtelierOp("pocket", { depth: 3, inset: 2 })}
            icon={<IconInset />}
          />
          <ToolBtn
            label="Undo"
            title={
              opsList.length > 1 || opsCount > 1
                ? "Annuler la dernière opération (ou dis « annule »)"
                : "Rien à annuler — seulement le solide de base"
            }
            disabled={busy || (!partId && !active) || (opsList.length <= 1 && opsCount <= 1)}
            onClick={() => void onAtelierUndo()}
            icon={<IconUndo />}
          />
        </div>

        <div className="p3d-tool-sep" aria-hidden />

        <div className="p3d-tool-group" role="group" aria-label="Scan">
          <ToolBtn
            label="Profondeur"
            title="Capture profondeur (démo)"
            disabled={busy}
            onClick={() => void onDepthDemo()}
            icon={<IconDepth />}
          />
          <ToolBtn
            label="Photos"
            title="Photogrammétrie depuis un dossier"
            disabled={busy}
            onClick={() => void onPhotoStart()}
            icon={<IconPhotos />}
          />
        </div>

        <div className="p3d-tool-sep" aria-hidden />

        <div className="p3d-tool-group" role="group" aria-label="Sélection">
          <ToolBtn
            label="Face"
            title="Sélectionner une face (repère 3D)"
            disabled={!active}
            pressed={faceSelectMode && !measureMode}
            onClick={() => {
              setMeasureMode(false);
              setFaceSelectMode((v) => !v);
            }}
            icon={<IconFace />}
          />
          <ToolBtn
            label="Cotation"
            title="Mesurer une distance (2 clics)"
            disabled={!active}
            pressed={measureMode}
            onClick={() => {
              setMeasureMode((v) => !v);
              setFaceSelectMode(false);
            }}
            icon={<IconMeasure />}
          />
          <ToolBtn
            label="Graphe"
            title="Lier la pièce au graphe (∈ pieces_3d)"
            disabled={busy || !active}
            onClick={() => void onLinkGraph()}
            icon={<IconGraph />}
          />
        </div>
      </div>

      <div className="p3d-body">
        <aside className="p3d-rail">
          <label className="p3d-field">
            Nom pièce
            <input
              value={pieceName}
              onChange={(e) => setPieceName(e.target.value)}
              placeholder="boitier_v1"
            />
          </label>

          <div className="p3d-prim">
            <div className="p3d-prim-head">
              <span>Forme de base</span>
              <strong>{PRIM_DEFAULTS[primKind].label}</strong>
            </div>
            {primKind === "box" || primKind === "wedge" ? (
              <>
                <label className="p3d-field">
                  L (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.sx}
                    onChange={(e) =>
                      setPrimParams((p) => ({ ...p, sx: Number(e.target.value) }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  l (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.sy}
                    onChange={(e) =>
                      setPrimParams((p) => ({ ...p, sy: Number(e.target.value) }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  H (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.sz}
                    onChange={(e) =>
                      setPrimParams((p) => ({ ...p, sz: Number(e.target.value) }))
                    }
                  />
                </label>
              </>
            ) : null}
            {primKind === "cylinder" ? (
              <>
                <label className="p3d-field">
                  Ø (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={0.5}
                    value={primParams.diameter}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        diameter: Number(e.target.value),
                      }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  Hauteur (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.height}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        height: Number(e.target.value),
                      }))
                    }
                  />
                </label>
              </>
            ) : null}
            {primKind === "sphere" ? (
              <label className="p3d-field">
                Rayon (mm)
                <input
                  type="number"
                  min={0.1}
                  step={0.5}
                  value={primParams.radius}
                  onChange={(e) =>
                    setPrimParams((p) => ({
                      ...p,
                      radius: Number(e.target.value),
                    }))
                  }
                />
              </label>
            ) : null}
            {primKind === "cone" ? (
              <>
                <label className="p3d-field">
                  R base (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={0.5}
                    value={primParams.radius1}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        radius1: Number(e.target.value),
                      }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  R sommet (mm)
                  <input
                    type="number"
                    min={0}
                    step={0.5}
                    value={primParams.radius2}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        radius2: Number(e.target.value),
                      }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  Hauteur (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.height}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        height: Number(e.target.value),
                      }))
                    }
                  />
                </label>
              </>
            ) : null}
            {primKind === "torus" ? (
              <>
                <label className="p3d-field">
                  R majeur (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={0.5}
                    value={primParams.radius_major}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        radius_major: Number(e.target.value),
                      }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  R tube (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={0.5}
                    value={primParams.radius_minor}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        radius_minor: Number(e.target.value),
                      }))
                    }
                  />
                </label>
              </>
            ) : null}
            {primKind === "bracket" ? (
              <>
                <label className="p3d-field">
                  Largeur (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.width}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        width: Number(e.target.value),
                      }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  Profondeur (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.depth}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        depth: Number(e.target.value),
                      }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  Hauteur (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={1}
                    value={primParams.height}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        height: Number(e.target.value),
                      }))
                    }
                  />
                </label>
                <label className="p3d-field">
                  Épaisseur (mm)
                  <input
                    type="number"
                    min={0.1}
                    step={0.5}
                    value={primParams.thickness}
                    onChange={(e) =>
                      setPrimParams((p) => ({
                        ...p,
                        thickness: Number(e.target.value),
                      }))
                    }
                  />
                </label>
              </>
            ) : null}
            <button
              type="button"
              className="p3d-prim-create"
              disabled={busy}
              onClick={() => void onAtelierNew()}
            >
              Créer {PRIM_DEFAULTS[primKind].label}
            </button>
          </div>

          <p className="p3d-mode">
            Atelier : {partId ? `${opsCount} op(s)` : "aucune pièce"}
            {facePick ? ` · face ${face}` : ""} ·{" "}
            {desktop ? "Desktop" : "Navigateur"}
          </p>

          {opsList.length > 0 ? (
            <div className="p3d-ops-tree">
              <div className="p3d-ops-head">
                <strong>Historique</strong>
                <span>{opsList.length} op(s)</span>
              </div>
              <ol className="p3d-ops-list">
                {opsList.map((op, i) => {
                  const name = String(op.op || "?");
                  const faceTag =
                    typeof op.face === "string" && op.face
                      ? ` · ${op.face}`
                      : "";
                  const detail =
                    op.distance != null
                      ? ` ${op.distance}mm${faceTag}`
                      : op.depth != null
                        ? ` ${op.depth}mm${faceTag}`
                        : op.radius != null
                          ? ` r=${op.radius}${faceTag}`
                          : op.diameter != null
                            ? ` Ø${op.diameter}${faceTag}`
                            : op.sx != null
                              ? ` ${op.sx}×${op.sy ?? "?"}×${op.sz ?? "?"}`
                              : faceTag;
                  return (
                    <li key={`${name}-${i}`}>
                      <button
                        type="button"
                        className="p3d-ops-item"
                        title="Tronquer après cette op (rebuild)"
                        disabled={busy || i === 0}
                        onClick={() => void onTruncateOps(i + 1)}
                      >
                        <span className="p3d-ops-idx">{i + 1}</span>
                        <span className="p3d-ops-name">
                          {name}
                          {detail}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ol>
              <p className="p3d-ops-hint">
                Clic sur une op → garder jusqu’ici (éditer l’arbre)
              </p>
            </div>
          ) : null}

          <ul className="p3d-list">
            {meshes.length === 0 ? (
              <li className="p3d-empty">
                Aucune pièce — clique « Créer Cube / plaque » (reconnecte-toi si
                erreur auth)
              </li>
            ) : (
              meshes.map((m) => (
                <li key={m.id} className="p3d-list-row">
                  <button
                    type="button"
                    className={active?.meta.id === m.id ? "p3d-active" : ""}
                    onClick={() => void loadMeta(m)}
                  >
                    <span>{m.name}</span>
                    <small>{m.source}</small>
                  </button>
                  <button
                    type="button"
                    className="p3d-del"
                    title={`Supprimer ${m.name}`}
                    aria-label={`Supprimer ${m.name}`}
                    disabled={busy}
                    onClick={(ev) => {
                      ev.stopPropagation();
                      void onDeleteMesh(m);
                    }}
                  >
                    ×
                  </button>
                </li>
              ))
            )}
          </ul>
          {bbox ? (
            <div className="p3d-metrics">
              <h4>BBox</h4>
              <p>
                {formatMm(bbox.size.x)} × {formatMm(bbox.size.y)} ×{" "}
                {formatMm(bbox.size.z)}
              </p>
            </div>
          ) : null}
          {distance != null ? (
            <div className="p3d-metrics">
              <h4>Distance</h4>
              <p>{formatMm(distance)}</p>
            </div>
          ) : null}
          {photoJob ? (
            <div className="p3d-metrics">
              <h4>Photo job</h4>
              <p>
                {photoJob.status} — {Math.round(photoJob.progress * 100)}%
              </p>
            </div>
          ) : null}
        </aside>

        <div className="p3d-stage">
          <MeshViewer
            buffer={active?.buffer ?? null}
            ext={active?.ext ?? null}
            measureMode={measureMode}
            selectFaceMode={faceSelectMode && !measureMode}
            onBBox={setBbox}
            onDistance={setDistance}
            onFacePick={onFacePick}
            apiRef={viewerApiRef}
          />
          <HandCameraOverlay
            enabled={handsOn}
            onToggle={setHandsOn}
            onFrame={onHandFrame}
          />
        </div>
      </div>

      {statusHint ? <p className="p3d-status">{statusHint}</p> : null}
      {error ? <p className="p3d-error">{error}</p> : null}
      {consigneReply ? (
        <p className="p3d-consigne-reply" title={consigneReply}>
          SINDIA : {consigneReply}
          {speaking ? " · …" : ""}
        </p>
      ) : null}

      <form className="p3d-consigne" onSubmit={(e) => void onConsigne(e)}>
        <div className="p3d-consigne-head">
          <label className="p3d-consigne-label" htmlFor="p3d-consigne-input">
            Consigne SINDIA
          </label>
          <div className="p3d-consigne-chips" role="group" aria-label="Voix atelier">
            <button
              type="button"
              className={`voice-chip voice-chip-composer${voice ? " on" : ""}`}
              role="switch"
              aria-checked={voice}
              aria-label={voice ? "Voix activée" : "Voix coupée"}
              title={voice ? "Voix ON (Piper lit les réponses)" : "Voix OFF"}
              onClick={() => {
                const on = !voice;
                setVoice(on);
                setVoiceOn(on);
              }}
            >
              <span className="voice-chip-dot" aria-hidden="true" />
              <span className="voice-chip-label">
                VOIX {voice ? "ON" : "OFF"}
              </span>
            </button>
            <button
              type="button"
              className={`voice-chip voice-chip-composer listen-chip${
                wake.enabled && wake.phase !== "off" ? " on" : ""
              }${wake.phase === "armed" ? " armed" : ""}${
                wake.phase === "denied" || wake.phase === "unsupported"
                  ? " bad"
                  : ""
              }`}
              role="switch"
              aria-checked={wake.enabled}
              aria-label={
                wake.phase === "armed"
                  ? "À l'écoute de ta consigne CAD"
                  : wake.enabled
                    ? "Écoute du mot SINDIA activée"
                    : "Écoute coupée"
              }
              title={
                wake.phase === "unsupported"
                  ? "Web Speech indisponible (Chrome/Edge recommandé)"
                  : wake.phase === "denied"
                    ? "Micro refusé — recliquer pour autoriser"
                    : wake.phase === "armed"
                      ? `À toi… ${wake.interim || ""}`
                      : wake.enabled
                        ? "Dis « SINDIA » puis ta consigne CAD"
                        : "Activer le micro (wake-word)"
              }
              onClick={() => wake.setArmed(!wake.enabled)}
            >
              <span className="voice-chip-dot" aria-hidden="true" />
              <span className="voice-chip-label">
                {wake.phase === "armed"
                  ? "À TOI"
                  : wake.phase === "denied"
                    ? "MICRO"
                    : wake.enabled
                      ? "ÉCOUTE"
                      : "MUTE"}
              </span>
            </button>
          </div>
        </div>
        {wake.phase === "armed" && wake.interim ? (
          <p className="p3d-listen-interim" aria-live="polite">
            {wake.interim}
          </p>
        ) : null}
        <div className="p3d-consigne-row">
          <input
            id="p3d-consigne-input"
            ref={consigneRef}
            value={consigne}
            onChange={(e) => setConsigne(e.target.value)}
            placeholder='Ex. « créé un cube de 10 de largeur par 20 de longueur par 5 de hauteur »'
            disabled={consigneBusy}
            autoComplete="off"
          />
          <button type="submit" disabled={consigneBusy || !consigne.trim()}>
            {consigneBusy ? "…" : "Envoyer"}
          </button>
        </div>
      </form>
    </div>
  );
}
