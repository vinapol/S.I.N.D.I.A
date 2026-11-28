import { useEffect, useRef, useState, type RefObject } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { OBJLoader } from "three/examples/jsm/loaders/OBJLoader.js";
import { PLYLoader } from "three/examples/jsm/loaders/PLYLoader.js";
import { STLExporter } from "three/examples/jsm/exporters/STLExporter.js";
import {
  applyHandOrbit,
  type OrbitCamApi,
} from "../../lib/handTracking/applyHandCamera";
import type { GestureFrame } from "../../lib/handTracking/gestures";
import { computeBBox, formatMm, type BBoxInfo } from "./meshMath";

export type AtelierFace =
  | "top"
  | "bottom"
  | "front"
  | "back"
  | "left"
  | "right";

/** Sélection face façon Blender / FreeCAD. */
export type FacePick = {
  face: AtelierFace;
  /** Point monde (mm). */
  point: { x: number; y: number; z: number };
  /** Normale monde unitaire. */
  normal: { x: number; y: number; z: number };
  /** Offset 2D sur la face (pour trou / poche), relatif au centre bbox. */
  uv: { x: number; y: number };
};

export type MeshViewerApi = {
  applyHand: (frame: GestureFrame) => void;
};

type Props = {
  buffer: ArrayBuffer | null;
  ext: string | null;
  measureMode: boolean;
  /** Mode sélection face (clic = pick). Activé par défaut hors cotation. */
  selectFaceMode?: boolean;
  onBBox?: (b: BBoxInfo | null) => void;
  onDistance?: (d: number | null) => void;
  onFacePick?: (pick: FacePick) => void;
  apiRef?: RefObject<MeshViewerApi | null>;
};

const FACE_LABEL: Record<AtelierFace, string> = {
  top: "top (haut)",
  bottom: "bottom (bas)",
  front: "front",
  back: "back",
  left: "left",
  right: "right",
};

const SELECT_COLOR = 0xff8c42;
const HOVER_COLOR = 0xffc078;
const BASE_COLOR = 0x7fb4ff;
const NORMAL_DOT = 0.9;
/** Tolérance plan (mm) — évite de prendre la face opposée parallèle. */
const PLANE_TOL = 0.15;
const CLICK_PX = 5;

/**
 * Convention viewer : Y-up (Three.js), après conversion CadQuery Z-up
 *   CQ (x,y,z) → Three (x, z, -y)
 * Donc top=+Y, front=−Z, right=+X — aligné avec FACE_SEL CadQuery.
 */
function normalToFace(n: THREE.Vector3): AtelierFace {
  const ax = Math.abs(n.x);
  const ay = Math.abs(n.y);
  const az = Math.abs(n.z);
  if (ay >= ax && ay >= az) return n.y >= 0 ? "top" : "bottom";
  if (az >= ax) return n.z >= 0 ? "back" : "front";
  return n.x >= 0 ? "right" : "left";
}

/** UV sur le plan face, dans les axes CadQuery (U=Xcq, V=Ycq sur top). */
function faceUv(
  face: AtelierFace,
  point: THREE.Vector3,
  center: THREE.Vector3,
): { x: number; y: number } {
  const lx = point.x - center.x;
  const ly = point.y - center.y;
  const lz = point.z - center.z;
  switch (face) {
    case "top":
    case "bottom":
      // Plan XZ Three = XY CadQuery ; Vcq = Ycq = −Zthree
      return { x: lx, y: -lz };
    case "front":
    case "back":
      // Plan XY Three : X = Xcq, Y = Zcq
      return { x: lx, y: ly };
    case "left":
    case "right":
      // Plan YZ Three : U = Ycq = −Z, V = Zcq = Y
      return { x: -lz, y: ly };
  }
}

/** Axes U/V stables du workplane (style FreeCAD), en Y-up. */
function faceAxes(face: AtelierFace): {
  u: THREE.Vector3;
  v: THREE.Vector3;
  n: THREE.Vector3;
} {
  switch (face) {
    case "top":
      return {
        u: new THREE.Vector3(1, 0, 0),
        v: new THREE.Vector3(0, 0, -1),
        n: new THREE.Vector3(0, 1, 0),
      };
    case "bottom":
      return {
        u: new THREE.Vector3(1, 0, 0),
        v: new THREE.Vector3(0, 0, 1),
        n: new THREE.Vector3(0, -1, 0),
      };
    case "front":
      return {
        u: new THREE.Vector3(1, 0, 0),
        v: new THREE.Vector3(0, 1, 0),
        n: new THREE.Vector3(0, 0, -1),
      };
    case "back":
      return {
        u: new THREE.Vector3(-1, 0, 0),
        v: new THREE.Vector3(0, 1, 0),
        n: new THREE.Vector3(0, 0, 1),
      };
    case "right":
      return {
        u: new THREE.Vector3(0, 0, -1),
        v: new THREE.Vector3(0, 1, 0),
        n: new THREE.Vector3(1, 0, 0),
      };
    case "left":
      return {
        u: new THREE.Vector3(0, 0, 1),
        v: new THREE.Vector3(0, 1, 0),
        n: new THREE.Vector3(-1, 0, 0),
      };
  }
}

/** CadQuery / OCC = Z-up → Three.js Y-up (grille au sol). */
function applyCadZUpToYUp(obj: THREE.Object3D) {
  obj.rotateX(-Math.PI / 2);
  obj.updateMatrixWorld(true);
}

function collectMeshes(root: THREE.Object3D): THREE.Mesh[] {
  const out: THREE.Mesh[] = [];
  root.traverse((ch) => {
    if ((ch as THREE.Mesh).isMesh) out.push(ch as THREE.Mesh);
  });
  return out;
}

/** Indices de triangles du même plan (normale + distance), pas juste parallèle. */
function gatherCoplanarFaces(
  geometry: THREE.BufferGeometry,
  seedFace: number,
  worldNormal: THREE.Vector3,
  matrixWorld: THREE.Matrix4,
  seedPointWorld: THREE.Vector3,
): number[] {
  const idx = geometry.index;
  const pos = geometry.getAttribute("position");
  if (!pos) return [seedFace];

  const faceCount = idx ? idx.count / 3 : pos.count / 3;
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const c = new THREE.Vector3();
  const n = new THREE.Vector3();
  const mid = new THREE.Vector3();
  const nRef = worldNormal.clone().normalize();
  const selected: number[] = [];

  for (let f = 0; f < faceCount; f++) {
    let i0: number;
    let i1: number;
    let i2: number;
    if (idx) {
      i0 = idx.getX(f * 3);
      i1 = idx.getX(f * 3 + 1);
      i2 = idx.getX(f * 3 + 2);
    } else {
      i0 = f * 3;
      i1 = f * 3 + 1;
      i2 = f * 3 + 2;
    }
    a.fromBufferAttribute(pos, i0).applyMatrix4(matrixWorld);
    b.fromBufferAttribute(pos, i1).applyMatrix4(matrixWorld);
    c.fromBufferAttribute(pos, i2).applyMatrix4(matrixWorld);
    n.subVectors(b, a).cross(c.clone().sub(a)).normalize();
    // Repli si aire nulle
    if (n.lengthSq() < 1e-12) {
      n.copy(nRef);
    }
    if (n.dot(nRef) < NORMAL_DOT) continue;
    mid.copy(a).add(b).add(c).multiplyScalar(1 / 3);
    const dist = Math.abs(mid.clone().sub(seedPointWorld).dot(nRef));
    if (dist <= PLANE_TOL) selected.push(f);
  }
  if (!selected.includes(seedFace)) selected.push(seedFace);
  return selected;
}

function buildHighlightGeo(
  geometry: THREE.BufferGeometry,
  faces: number[],
): THREE.BufferGeometry {
  const idx = geometry.index;
  const pos = geometry.getAttribute("position");
  const verts: number[] = [];
  const a = new THREE.Vector3();
  const b = new THREE.Vector3();
  const c = new THREE.Vector3();

  for (const f of faces) {
    let i0: number;
    let i1: number;
    let i2: number;
    if (idx) {
      i0 = idx.getX(f * 3);
      i1 = idx.getX(f * 3 + 1);
      i2 = idx.getX(f * 3 + 2);
    } else {
      i0 = f * 3;
      i1 = f * 3 + 1;
      i2 = f * 3 + 2;
    }
    a.fromBufferAttribute(pos, i0);
    b.fromBufferAttribute(pos, i1);
    c.fromBufferAttribute(pos, i2);
    verts.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(verts, 3));
  geo.computeVertexNormals();
  return geo;
}

/** Oriente un objet plat (XY) pour que sa normale locale +Z suive `n`. */
function orientFlatToNormal(obj: THREE.Object3D, n: THREE.Vector3) {
  const nn = n.clone().normalize();
  // CircleGeometry est dans XY, normale +Z — on aligne +Z sur n.
  const quat = new THREE.Quaternion().setFromUnitVectors(
    new THREE.Vector3(0, 0, 1),
    nn,
  );
  obj.quaternion.copy(quat);
}

/** Repère face : disque dans le plan + axes U/V + normale (style FreeCAD). */
function makeFaceGizmo(
  origin: THREE.Vector3,
  face: AtelierFace,
  size: number,
): THREE.Group {
  const g = new THREE.Group();
  g.name = "face-gizmo";
  const { u, v, n } = faceAxes(face);

  const disk = new THREE.Mesh(
    new THREE.CircleGeometry(size * 0.18, 28),
    new THREE.MeshBasicMaterial({
      color: 0xff8c42,
      transparent: true,
      opacity: 0.55,
      side: THREE.DoubleSide,
      depthTest: false,
    }),
  );
  disk.position.copy(origin).addScaledVector(n, size * 0.02);
  orientFlatToNormal(disk, n);
  disk.renderOrder = 10;
  g.add(disk);

  const ring = new THREE.Mesh(
    new THREE.RingGeometry(size * 0.18, size * 0.22, 28),
    new THREE.MeshBasicMaterial({
      color: 0xffc078,
      transparent: true,
      opacity: 0.9,
      side: THREE.DoubleSide,
      depthTest: false,
    }),
  );
  ring.position.copy(disk.position);
  ring.quaternion.copy(disk.quaternion);
  ring.renderOrder = 11;
  g.add(ring);

  const addArrow = (dir: THREE.Vector3, color: number, len: number) => {
    const arrow = new THREE.ArrowHelper(
      dir.clone().normalize(),
      origin.clone().addScaledVector(n, size * 0.03),
      len,
      color,
      len * 0.28,
      len * 0.16,
    );
    arrow.renderOrder = 12;
    arrow.cone.renderOrder = 12;
    arrow.line.renderOrder = 12;
    g.add(arrow);
  };
  addArrow(n, 0xff8c42, size); // normale
  addArrow(u, 0xe5734a, size * 0.55); // U
  addArrow(v, 0x7fd6a8, size * 0.55); // V
  return g;
}

function disposeObject3D(obj: THREE.Object3D) {
  obj.traverse((ch) => {
    const mesh = ch as THREE.Mesh;
    if (mesh.geometry) mesh.geometry.dispose();
    const mat = mesh.material;
    if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
    else if (mat) (mat as THREE.Material).dispose();
  });
}

export function MeshViewer({
  buffer,
  ext,
  measureMode,
  selectFaceMode = true,
  onBBox,
  onDistance,
  onFacePick,
  apiRef,
}: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<{
    renderer: THREE.WebGLRenderer;
    scene: THREE.Scene;
    camera: THREE.PerspectiveCamera;
    controls: OrbitControls;
    root: THREE.Group;
    mesh: THREE.Object3D | null;
    points: THREE.Vector3[];
    markers: THREE.Mesh[];
    line: THREE.Line | null;
    raycaster: THREE.Raycaster;
    pointer: THREE.Vector2;
    hover: THREE.Mesh | null;
    select: THREE.Mesh | null;
    gizmo: THREE.Group | null;
    gizmoSize: number;
    bboxCenter: THREE.Vector3;
    syncOrbitButtons: () => void;
  } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [pickedLabel, setPickedLabel] = useState<string | null>(null);

  const measureModeRef = useRef(measureMode);
  measureModeRef.current = measureMode;
  const selectFaceModeRef = useRef(selectFaceMode);
  selectFaceModeRef.current = selectFaceMode;
  const onBBoxRef = useRef(onBBox);
  onBBoxRef.current = onBBox;
  const onDistanceRef = useRef(onDistance);
  onDistanceRef.current = onDistance;
  const onFacePickRef = useRef(onFacePick);
  onFacePickRef.current = onFacePick;

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0a1018);

    const camera = new THREE.PerspectiveCamera(
      45,
      host.clientWidth / Math.max(1, host.clientHeight),
      0.01,
      5000,
    );
    camera.position.set(80, 60, 100);

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(host.clientWidth, host.clientHeight);
    host.replaceChildren(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.touches = {
      ONE: THREE.TOUCH.ROTATE,
      TWO: THREE.TOUCH.DOLLY_PAN,
    };

    function syncOrbitButtons() {
      // Mode Face : gauche = pick ; sinon gauche = orbit.
      if (selectFaceModeRef.current && !measureModeRef.current) {
        controls.mouseButtons = {
          LEFT: -1 as THREE.MOUSE,
          MIDDLE: THREE.MOUSE.ROTATE,
          RIGHT: THREE.MOUSE.PAN,
        };
      } else {
        controls.mouseButtons = {
          LEFT: THREE.MOUSE.ROTATE,
          MIDDLE: THREE.MOUSE.DOLLY,
          RIGHT: THREE.MOUSE.PAN,
        };
      }
    }
    syncOrbitButtons();

    const hemi = new THREE.HemisphereLight(0xb8d4ff, 0x1a1a1a, 1.1);
    scene.add(hemi);
    const dir = new THREE.DirectionalLight(0xffffff, 0.85);
    dir.position.set(40, 80, 30);
    scene.add(dir);

    const grid = new THREE.GridHelper(200, 20, 0x2a3a50, 0x1a2535);
    scene.add(grid);

    const root = new THREE.Group();
    scene.add(root);

    const ctx = {
      renderer,
      scene,
      camera,
      controls,
      root,
      mesh: null as THREE.Object3D | null,
      points: [] as THREE.Vector3[],
      markers: [] as THREE.Mesh[],
      line: null as THREE.Line | null,
      raycaster: new THREE.Raycaster(),
      pointer: new THREE.Vector2(),
      hover: null as THREE.Mesh | null,
      select: null as THREE.Mesh | null,
      gizmo: null as THREE.Group | null,
      gizmoSize: 12,
      bboxCenter: new THREE.Vector3(),
      syncOrbitButtons,
    };
    sceneRef.current = ctx;

    const orbitApi: OrbitCamApi = {
      getPosition: () => ({
        x: camera.position.x,
        y: camera.position.y,
        z: camera.position.z,
      }),
      getTarget: () => ({
        x: controls.target.x,
        y: controls.target.y,
        z: controls.target.z,
      }),
      setCamera: (pos, target) => {
        camera.position.set(pos.x, pos.y, pos.z);
        controls.target.set(target.x, target.y, target.z);
        controls.update();
      },
    };

    if (apiRef) {
      apiRef.current = {
        applyHand: (frame) => {
          if (measureModeRef.current) return;
          applyHandOrbit(orbitApi, frame);
        },
      };
    }

    let raf = 0;
    const loop = () => {
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);

    function onResize() {
      if (!host) return;
      const w = host.clientWidth;
      const h = Math.max(1, host.clientHeight);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    }
    const ro = new ResizeObserver(onResize);
    ro.observe(host);

    function clearMeasure() {
      for (const m of ctx.markers) {
        ctx.root.remove(m);
        m.geometry.dispose();
        (m.material as THREE.Material).dispose();
      }
      ctx.markers = [];
      ctx.points = [];
      if (ctx.line) {
        ctx.root.remove(ctx.line);
        ctx.line.geometry.dispose();
        (ctx.line.material as THREE.Material).dispose();
        ctx.line = null;
      }
      onDistanceRef.current?.(null);
    }

    function addMarker(p: THREE.Vector3) {
      const geo = new THREE.SphereGeometry(1.2, 16, 16);
      const mat = new THREE.MeshBasicMaterial({ color: 0xffb347 });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.copy(p);
      ctx.root.add(mesh);
      ctx.markers.push(mesh);
      ctx.points.push(p.clone());
    }

    function clearOverlay(kind: "hover" | "select") {
      const key = kind;
      const mesh = ctx[key];
      if (!mesh) return;
      ctx.root.remove(mesh);
      mesh.geometry.dispose();
      (mesh.material as THREE.Material).dispose();
      ctx[key] = null;
    }

    function clearGizmo() {
      if (!ctx.gizmo) return;
      ctx.root.remove(ctx.gizmo);
      disposeObject3D(ctx.gizmo);
      ctx.gizmo = null;
    }

    function placeGizmo(origin: THREE.Vector3, face: AtelierFace) {
      clearGizmo();
      ctx.gizmo = makeFaceGizmo(origin, face, ctx.gizmoSize);
      ctx.root.add(ctx.gizmo);
    }

    function setOverlay(
      kind: "hover" | "select",
      source: THREE.Mesh,
      faces: number[],
      color: number,
      opacity: number,
    ) {
      clearOverlay(kind);
      const geo = buildHighlightGeo(source.geometry, faces);
      geo.applyMatrix4(source.matrixWorld);
      const mat = new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity,
        side: THREE.DoubleSide,
        depthTest: true,
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
      });
      const overlay = new THREE.Mesh(geo, mat);
      // Légère extrusion visuelle
      overlay.renderOrder = 2;
      ctx.root.add(overlay);
      ctx[kind] = overlay;
    }

    function hitTest(clientX: number, clientY: number) {
      if (!ctx.mesh) return null;
      const rect = renderer.domElement.getBoundingClientRect();
      ctx.pointer.x = ((clientX - rect.left) / rect.width) * 2 - 1;
      ctx.pointer.y = -((clientY - rect.top) / rect.height) * 2 + 1;
      ctx.raycaster.setFromCamera(ctx.pointer, camera);
      const meshes = collectMeshes(ctx.mesh);
      const hits = ctx.raycaster.intersectObjects(meshes, false);
      if (!hits.length) return null;
      const hit = hits[0];
      const mesh = hit.object as THREE.Mesh;
      if (hit.faceIndex == null || !hit.face) return null;
      return { hit, mesh };
    }

    function normalMatrixOf(mesh: THREE.Mesh) {
      const m = new THREE.Matrix3().getNormalMatrix(mesh.matrixWorld);
      return m;
    }

    let downX = 0;
    let downY = 0;
    let dragging = false;

    function onPointerDown(ev: PointerEvent) {
      if (ev.button !== 0) return;
      downX = ev.clientX;
      downY = ev.clientY;
      dragging = false;
    }

    function onPointerMove(ev: PointerEvent) {
      if (
        Math.hypot(ev.clientX - downX, ev.clientY - downY) > CLICK_PX
      ) {
        dragging = true;
      }
      if (measureModeRef.current || !selectFaceModeRef.current || !ctx.mesh) {
        clearOverlay("hover");
        return;
      }
      const res = hitTest(ev.clientX, ev.clientY);
      if (!res) {
        clearOverlay("hover");
        renderer.domElement.style.cursor = "";
        return;
      }
      renderer.domElement.style.cursor = "pointer";
      const { hit, mesh } = res;
      const nMat = normalMatrixOf(mesh);
      const worldN = hit.face!.normal
        .clone()
        .applyMatrix3(nMat)
        .normalize();
      mesh.updateMatrixWorld(true);
      const faces = gatherCoplanarFaces(
        mesh.geometry,
        hit.faceIndex!,
        worldN,
        mesh.matrixWorld,
        hit.point,
      );
      setOverlay("hover", mesh, faces, HOVER_COLOR, 0.35);
    }

    function onPointerUp(ev: PointerEvent) {
      if (ev.button !== 0) return;
      if (dragging) return;
      if (Math.hypot(ev.clientX - downX, ev.clientY - downY) > CLICK_PX) return;

      // Cotation
      if (measureModeRef.current && ctx.mesh) {
        const res = hitTest(ev.clientX, ev.clientY);
        if (!res) return;
        const p = res.hit.point;
        if (ctx.points.length >= 2) clearMeasure();
        addMarker(p);
        if (ctx.points.length === 2) {
          const geo = new THREE.BufferGeometry().setFromPoints(ctx.points);
          const mat = new THREE.LineBasicMaterial({ color: 0x7fd6a8 });
          ctx.line = new THREE.Line(geo, mat);
          ctx.root.add(ctx.line);
          onDistanceRef.current?.(ctx.points[0].distanceTo(ctx.points[1]));
        }
        return;
      }

      // Sélection face (Blender / FreeCAD) + repère
      if (!selectFaceModeRef.current || !ctx.mesh) return;
      const res = hitTest(ev.clientX, ev.clientY);
      if (!res) {
        clearOverlay("select");
        clearGizmo();
        setPickedLabel(null);
        return;
      }
      const { hit, mesh } = res;
      const nMat = normalMatrixOf(mesh);
      const worldN = hit.face!.normal
        .clone()
        .applyMatrix3(nMat)
        .normalize();
      mesh.updateMatrixWorld(true);
      const faces = gatherCoplanarFaces(
        mesh.geometry,
        hit.faceIndex!,
        worldN,
        mesh.matrixWorld,
        hit.point,
      );
      setOverlay("select", mesh, faces, SELECT_COLOR, 0.55);
      clearOverlay("hover");

      const face = normalToFace(worldN);
      placeGizmo(hit.point.clone(), face);
      const point = hit.point;
      const uv = faceUv(face, point, ctx.bboxCenter);
      const axes = faceAxes(face);
      const pick: FacePick = {
        face,
        point: { x: point.x, y: point.y, z: point.z },
        normal: { x: axes.n.x, y: axes.n.y, z: axes.n.z },
        uv,
      };
      setPickedLabel(FACE_LABEL[face]);
      onFacePickRef.current?.(pick);
    }

    function onPointerLeave() {
      clearOverlay("hover");
      renderer.domElement.style.cursor = "";
    }

    renderer.domElement.addEventListener("pointerdown", onPointerDown);
    renderer.domElement.addEventListener("pointermove", onPointerMove);
    renderer.domElement.addEventListener("pointerup", onPointerUp);
    renderer.domElement.addEventListener("pointerleave", onPointerLeave);

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onPointerDown);
      renderer.domElement.removeEventListener("pointermove", onPointerMove);
      renderer.domElement.removeEventListener("pointerup", onPointerUp);
      renderer.domElement.removeEventListener("pointerleave", onPointerLeave);
      controls.dispose();
      renderer.dispose();
      sceneRef.current = null;
      if (apiRef) apiRef.current = null;
      host.replaceChildren();
    };
  }, [apiRef]);

  useEffect(() => {
    const ctx = sceneRef.current;
    if (!ctx) return;
    setErr(null);
    setPickedLabel(null);

    while (ctx.root.children.length) {
      const c = ctx.root.children[0];
      ctx.root.remove(c);
    }
    ctx.mesh = null;
    ctx.points = [];
    ctx.markers = [];
    ctx.line = null;
    ctx.hover = null;
    ctx.select = null;
    ctx.gizmo = null;
    onBBoxRef.current?.(null);
    onDistanceRef.current?.(null);

    if (!buffer || !ext) return;

    const lower = ext.toLowerCase();
    try {
      let obj: THREE.Object3D;
      if (lower === "stl") {
        const geo = new STLLoader().parse(buffer);
        geo.computeVertexNormals();
        const mat = new THREE.MeshStandardMaterial({
          color: BASE_COLOR,
          metalness: 0.15,
          roughness: 0.55,
        });
        obj = new THREE.Mesh(geo, mat);
      } else if (lower === "obj") {
        const text = new TextDecoder().decode(buffer);
        obj = new OBJLoader().parse(text);
        obj.traverse((ch) => {
          if ((ch as THREE.Mesh).isMesh) {
            (ch as THREE.Mesh).material = new THREE.MeshStandardMaterial({
              color: BASE_COLOR,
              metalness: 0.15,
              roughness: 0.55,
            });
          }
        });
      } else if (lower === "ply") {
        const geo = new PLYLoader().parse(buffer);
        geo.computeVertexNormals();
        obj = new THREE.Mesh(
          geo,
          new THREE.MeshStandardMaterial({
            color: BASE_COLOR,
            metalness: 0.15,
            roughness: 0.55,
            vertexColors: Boolean(geo.getAttribute("color")),
          }),
        );
      } else {
        setErr(`Format non supporté: .${ext}`);
        return;
      }

      // CadQuery exporte Z-up ; la grille Three.js est Y-up.
      applyCadZUpToYUp(obj);
      ctx.root.add(obj);
      ctx.mesh = obj;
      const bbox = computeBBox(obj);
      ctx.bboxCenter.set(bbox.center.x, bbox.center.y, bbox.center.z);
      onBBoxRef.current?.(bbox);

      const maxDim = Math.max(bbox.size.x, bbox.size.y, bbox.size.z, 1);
      ctx.gizmoSize = Math.max(6, maxDim * 0.18);
      ctx.camera.position.set(maxDim * 1.6, maxDim * 1.1, maxDim * 1.8);
      ctx.controls.target.set(bbox.center.x, bbox.center.y, bbox.center.z);
      ctx.controls.update();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }, [buffer, ext]);

  useEffect(() => {
    sceneRef.current?.syncOrbitButtons();
  }, [selectFaceMode, measureMode]);

  return (
    <div className="p3d-viewer">
      <div ref={hostRef} className="p3d-canvas" />
      {err ? <p className="p3d-error">{err}</p> : null}
      {measureMode ? (
        <p className="p3d-hint">Clique 2 points sur la pièce pour mesurer</p>
      ) : selectFaceMode ? (
        <p className="p3d-hint">
          {pickedLabel
            ? `Face active : ${pickedLabel} (repère orange)`
            : "Mode Face — clic sur une face · molette = orbit"}
        </p>
      ) : (
        <p className="p3d-hint">Active « Face » pour sélectionner une face</p>
      )}
    </div>
  );
}

/** Exporte le mesh courant (buffer STL) en ASCII via un parse + re-export. */
export async function bufferToStlAscii(
  buffer: ArrayBuffer,
  ext: string,
): Promise<string | null> {
  const lower = ext.toLowerCase();
  let obj: THREE.Object3D;
  if (lower === "stl") {
    const geo = new STLLoader().parse(buffer);
    obj = new THREE.Mesh(geo);
  } else if (lower === "obj") {
    obj = new OBJLoader().parse(new TextDecoder().decode(buffer));
  } else if (lower === "ply") {
    obj = new THREE.Mesh(new PLYLoader().parse(buffer));
  } else {
    return null;
  }
  const exporter = new STLExporter();
  return exporter.parse(obj, { binary: false });
}

export { formatMm };
