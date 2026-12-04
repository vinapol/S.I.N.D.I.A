import { ensureRnThreeShims } from '../../lib/rnThreeShims';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  StyleSheet,
  Text,
  View,
  type StyleProp,
  type ViewStyle,
} from 'react-native';
import { Asset } from 'expo-asset';
import { GLView, type ExpoWebGLRenderingContext } from 'expo-gl';
import { loadAsync } from 'expo-three';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';

ensureRnThreeShims();

const GLB = require('../../../assets/avatar/sindia.glb');
const IRIS = require('../../../assets/avatar/sindia_iris.png');
const SHORT = require('../../../assets/avatar/sindia_short.png');
const BOOTS = require('../../../assets/avatar/sindia_boots.png');

/** Même palette que le web AvatarViewport. */
const PINK_HAIR = 0xc858aa;
const PINK_HAIR_DEEP = 0xa04088;
const PINK_ACCENT = 0xe91e8c;
const SKIN = 0xc88e6e;
const SHIRT = 0xf7f5f8;
const DARK = 0x121216;
const EYE_WHITE = 0xffffff;

const BLINK_EVERY_MS = 3200;
const BLINK_CLOSE_MS = 90;
const BLINK_HOLD_MS = 70;
const BLINK_OPEN_MS = 110;

const PART_COLOR: Record<string, number> = {
  Body: SKIN,
  'Body.001': SKIN,
  Body001: SKIN,
  Eyes: EYE_WHITE,
  Eyesbrows: PINK_ACCENT,
  Hair: PINK_HAIR,
  Hair_scalp: PINK_HAIR_DEEP,
  Hoodie: SHIRT,
  Necktie: PINK_ACCENT,
  Short: DARK,
  Socks: DARK,
  Boots: DARK,
};

const MAT_COLOR: Record<string, number> = {
  sindia_skin: SKIN,
  sindia_eyes: EYE_WHITE,
  sindia_pinkaccent: PINK_ACCENT,
  sindia_pinktrim: PINK_ACCENT,
  sindia_hair: PINK_HAIR,
  sindia_shirt: SHIRT,
  sindia_dark: DARK,
};

type Props = {
  speaking?: boolean;
  /** Vue Live compacte au-dessus des contrôles (corps entier, viewport réduit). */
  compact?: boolean;
  style?: StyleProp<ViewStyle>;
};

type PartMaps = {
  iris?: THREE.Texture | null;
  short?: THREE.Texture | null;
  boots?: THREE.Texture | null;
};

type MorphTarget = {
  mesh: THREE.Mesh;
  index: number;
};

/**
 * three ≥ r163 refuse tout contexte `instanceof WebGLRenderingContext`.
 * Sur Expo Go, le contexte expo-gl reste souvent W1 côté instanceof.
 * On remplace temporairement W1 par un stub dont `instanceof` est toujours faux.
 */
function createRenderer(gl: ExpoWebGLRenderingContext): THREE.WebGLRenderer {
  const g = globalThis as unknown as Record<string, unknown>;
  const savedW1 = g.WebGLRenderingContext;
  const W2 = g.WebGL2RenderingContext as
    | (new () => unknown)
    | undefined;

  function StubW1() {}
  Object.defineProperty(StubW1, Symbol.hasInstance, {
    configurable: true,
    value(instance: unknown) {
      if (W2 && instance instanceof (W2 as new () => object)) return false;
      const anyGl = instance as { createVertexArray?: unknown };
      if (instance && typeof anyGl.createVertexArray === 'function') {
        return false;
      }
      return false;
    },
  });

  try {
    g.WebGLRenderingContext = StubW1;
    return new THREE.WebGLRenderer({
      canvas: {
        width: gl.drawingBufferWidth,
        height: gl.drawingBufferHeight,
        style: {},
        addEventListener: () => {},
        removeEventListener: () => {},
        clientWidth: gl.drawingBufferWidth,
        clientHeight: gl.drawingBufferHeight,
        getContext: () => gl,
      } as unknown as HTMLCanvasElement,
      context: gl as unknown as WebGL2RenderingContext,
      alpha: true,
      antialias: false,
      powerPreference: 'low-power',
    });
  } finally {
    g.WebGLRenderingContext = savedW1;
  }
}

function makeToonGradient(): THREE.DataTexture {
  const data = new Uint8Array([
    70, 45, 72, 255,
    110, 75, 105, 255,
    185, 155, 175, 255,
    255, 245, 255, 255,
  ]);
  const tex = new THREE.DataTexture(data, 4, 1);
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestFilter;
  tex.needsUpdate = true;
  return tex;
}

function matLooksOutline(matNames: string[]): boolean {
  return (
    matNames.length > 0 &&
    matNames.every((name: string) => name.includes('outline'))
  );
}

function partNameOf(obj: THREE.Object3D): string {
  let cur: THREE.Object3D | null = obj;
  while (cur) {
    const name: string = cur.name || '';
    if (PART_COLOR[name]) return name;
    const bare: string = name.replace(/\.\d+$/, '');
    if (PART_COLOR[bare]) return bare;
    const m = name.match(/^(Body|Hair|Hoodie|Boots|Eyes|Short|Socks|Necktie)/i);
    if (m?.[1]) return m[1];
    cur = cur.parent;
  }
  return obj.name || '';
}

function enableMorphs(mat: THREE.Material, normals = false): void {
  const anyMat = mat as THREE.Material & {
    morphTargets?: boolean;
    morphNormals?: boolean;
  };
  anyMat.morphTargets = true;
  if (normals) anyMat.morphNormals = true;
}

function collectMorph(root: THREE.Object3D, key: string): MorphTarget[] {
  const out: MorphTarget[] = [];
  root.traverse((obj) => {
    if (!(obj instanceof THREE.Mesh) || !obj.visible) return;
    const dict = obj.morphTargetDictionary;
    const infl = obj.morphTargetInfluences;
    if (!dict || !infl) return;
    const idx = dict[key];
    if (typeof idx === 'number') out.push({ mesh: obj, index: idx });
  });
  return out;
}

function setMorph(targets: MorphTarget[], value: number) {
  const v = Math.min(1, Math.max(0, value));
  for (const t of targets) {
    if (t.mesh.morphTargetInfluences) {
      t.mesh.morphTargetInfluences[t.index] = v;
    }
  }
}

function applyGuiltyGearLook(
  root: THREE.Object3D,
  gradientMap: THREE.DataTexture,
  maps: PartMaps = {},
) {
  root.traverse((obj) => {
    if (!(obj instanceof THREE.Mesh)) return;
    const srcMats = Array.isArray(obj.material)
      ? obj.material
      : [obj.material];
    const matNames = srcMats.map((m) => String(m?.name || '').toLowerCase());
    const part = partNameOf(obj);
    const baseHex =
      PART_COLOR[part] ?? PART_COLOR[part.replace(/\.\d+$/, '')] ?? SKIN;

    if (matLooksOutline(matNames)) {
      obj.visible = false;
      return;
    }

    const first = srcMats[0];
    const raw = String(first?.name || '');
    const name = raw.toLowerCase().replace(/\.\d+$/, '');
    let hex = baseHex;
    if (name in MAT_COLOR) hex = MAT_COLOR[name]!;
    if (/^Eyes$/i.test(part) || name.includes('eyes')) hex = EYE_WHITE;
    if (/^Hair/i.test(part) || name.includes('hair')) hex = PINK_HAIR;
    if (
      /^Necktie$/i.test(part) ||
      name.includes('pinkaccent') ||
      name.includes('pinktrim')
    ) {
      hex = PINK_ACCENT;
    }

    const isEyes = /^Eyes$/i.test(part);
    const isHair = /^Hair/i.test(part) || name.includes('hair');
    const isShort = /^Short$/i.test(part);
    const isBoots = /^Boots$/i.test(part);
    const partMap = isEyes
      ? maps.iris
      : isShort
        ? maps.short
        : isBoots
          ? maps.boots
          : null;

    const hasMorphs = Boolean(
      obj.morphTargetInfluences && obj.morphTargetInfluences.length,
    );

    if (isEyes) {
      const mat = new THREE.MeshBasicMaterial({
        map: partMap ?? null,
        color: EYE_WHITE,
        side: THREE.DoubleSide,
      });
      if (hasMorphs) enableMorphs(mat);
      obj.material = mat;
      obj.scale.multiplyScalar(1.45);
      obj.renderOrder = 2;
    } else if (isHair) {
      const mat = new THREE.MeshToonMaterial({
        color: PINK_HAIR,
        gradientMap,
        side: THREE.DoubleSide,
      });
      if (hasMorphs) enableMorphs(mat, true);
      obj.material = mat;
    } else {
      const mat = new THREE.MeshToonMaterial({
        color: hex,
        map: partMap ?? null,
        gradientMap,
        side: THREE.DoubleSide,
      });
      if (hasMorphs) enableMorphs(mat, true);
      obj.material = mat;
    }
    obj.castShadow = false;
    obj.receiveShadow = false;
    obj.frustumCulled = false;
  });
}

function stripRootTranslation(clip: THREE.AnimationClip): THREE.AnimationClip {
  const tracks = clip.tracks.filter((t) => {
    const n = t.name.toLowerCase();
    if (n.includes('hips') && n.includes('position')) return false;
    return true;
  });
  return new THREE.AnimationClip(clip.name, clip.duration, tracks);
}

function skeletonBox(root: THREE.Object3D): THREE.Box3 {
  const box = new THREE.Box3();
  const tmp = new THREE.Vector3();
  root.updateMatrixWorld(true);
  root.traverse((obj) => {
    if (!(obj instanceof THREE.SkinnedMesh)) return;
    obj.skeleton.update();
    for (const bone of obj.skeleton.bones) {
      box.expandByPoint(bone.getWorldPosition(tmp));
    }
  });
  return box;
}

function findBone(root: THREE.Object3D, re: RegExp): THREE.Bone | null {
  let found: THREE.Bone | null = null;
  root.traverse((obj) => {
    if (found) return;
    if ((obj as THREE.Bone).isBone && re.test(obj.name)) {
      found = obj as THREE.Bone;
    }
  });
  return found;
}

/**
 * AABB corps entier : géométrie (semelles / mesh) ∪ os skinnés (pose),
 * plus une marge pieds/tête — les os seuls coupent souvent les boots.
 */
function fullBodyBox(root: THREE.Object3D): THREE.Box3 {
  root.updateMatrixWorld(true);
  const box = new THREE.Box3();
  const meshBox = new THREE.Box3().setFromObject(root);
  const skBox = skeletonBox(root);
  if (!meshBox.isEmpty()) box.copy(meshBox);
  if (!skBox.isEmpty()) {
    if (box.isEmpty()) box.copy(skBox);
    else box.union(skBox);
  }
  if (box.isEmpty()) return box;
  const h = Math.max(box.max.y - box.min.y, 0.001);
  // Semelles sous les chevilles + cheveux / morphs
  box.min.y -= h * 0.06;
  box.max.y += h * 0.04;
  box.min.x -= h * 0.02;
  box.max.x += h * 0.02;
  return box;
}

function pickClip(
  clips: THREE.AnimationClip[],
  patterns: RegExp[],
): THREE.AnimationClip | null {
  for (const re of patterns) {
    const hit = clips.find((c) => re.test(c.name) && c.duration > 0.35);
    if (hit) return hit;
  }
  return null;
}

/**
 * Ancre les pieds à y=0 et cadre la caméra sur l'AABB complète (pieds→tête).
 * Distance dérivée du FOV + hauteur/largeur — pas un crop buste.
 */
function frameFullBody(
  camera: THREE.PerspectiveCamera,
  root: THREE.Object3D,
  aspect: number,
) {
  root.updateMatrixWorld(true);
  let box = fullBodyBox(root);
  if (box.isEmpty()) return;

  const center0 = box.getCenter(new THREE.Vector3());
  root.position.x += -center0.x;
  root.position.z += -center0.z;
  root.position.y += -box.min.y;
  root.updateMatrixWorld(true);

  box = fullBodyBox(root);
  if (box.isEmpty()) return;

  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const safeAspect = Math.max(aspect, 0.35);

  // Vue Live haute/étroite : FOV vertical fixe, on fit d'abord la hauteur.
  // Marge serrée → skin plus grand tout en gardant pieds→tête visibles.
  const vFovDeg = 30;
  const vFov = THREE.MathUtils.degToRad(vFovDeg);
  const margin = 1.1;
  const fitH = Math.max(size.y, 0.9) * margin;
  const fitW = Math.max(size.x, size.z, 0.4) * margin;
  const distFromHeight = fitH / 2 / Math.tan(vFov / 2);
  const hFov = 2 * Math.atan(Math.tan(vFov / 2) * safeAspect);
  const distFromWidth = fitW / 2 / Math.tan(hFov / 2);
  const dist = Math.max(distFromHeight, distFromWidth) * 1.0;

  camera.fov = vFovDeg;
  camera.aspect = aspect;
  camera.near = 0.05;
  camera.far = Math.max(80, dist * 12);
  // Légère biais tête : un peu plus de marge sous les pieds (idle / bounce).
  const lookY = center.y + size.y * 0.02;
  camera.position.set(center.x, lookY, center.z + dist);
  camera.lookAt(center.x, lookY, center.z);
  camera.updateProjectionMatrix();
}

async function loadPartTexture(mod: number): Promise<THREE.Texture | null> {
  try {
    const tex = (await loadAsync(mod)) as THREE.Texture;
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    return tex;
  } catch (e) {
    console.warn('[AvatarGLB] texture load failed', e);
    return null;
  }
}

/** Charge le GLB via fetch + parse (évite FileLoader / ProgressEvent). */
async function loadAvatarGltf(): Promise<{
  scene: THREE.Group;
  animations: THREE.AnimationClip[];
}> {
  const asset = Asset.fromModule(GLB);
  await asset.downloadAsync();
  const uri = asset.localUri || asset.uri;
  if (!uri) throw new Error('asset GLB introuvable');

  const res = await fetch(uri);
  if (!res.ok) throw new Error(`GLB HTTP ${res.status}`);
  const buffer = await res.arrayBuffer();

  const loader = new GLTFLoader();
  return await new Promise((resolve, reject) => {
    try {
      loader.parse(
        buffer,
        '',
        (gltf) =>
          resolve({
            scene: gltf.scene,
            animations: gltf.animations || [],
          }),
        (err) =>
          reject(err instanceof Error ? err : new Error(String(err))),
      );
    } catch (e) {
      reject(e instanceof Error ? e : new Error(String(e)));
    }
  });
}

/**
 * Avatar 3D (GLB) en overlay caméra — corps entier.
 * Matériaux toon / textures alignés sur le web AvatarViewport.
 */
export default function AvatarGLB({
  speaking = false,
  compact = false,
  style,
}: Props) {
  const speakingRef = useRef(speaking);
  speakingRef.current = speaking;
  const rafRef = useRef<number | null>(null);
  const disposedRef = useRef(false);
  const sessionRef = useRef(0);
  const [status, setStatus] = useState<'loading' | 'ready' | 'fallback'>(
    'loading',
  );
  const [glKey, setGlKey] = useState(0);
  const retriedRef = useRef(false);

  useEffect(() => {
    return () => {
      disposedRef.current = true;
      sessionRef.current += 1;
      if (rafRef.current != null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, []);

  const failSoft = useCallback((reason: string) => {
    if (disposedRef.current) return;
    console.warn('[AvatarGLB]', reason);
    if (rafRef.current != null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (!retriedRef.current) {
      retriedRef.current = true;
      sessionRef.current += 1;
      setStatus('loading');
      setGlKey((k) => k + 1);
      return;
    }
    setStatus('fallback');
  }, []);

  const onContextCreate = useCallback(
    async (gl: ExpoWebGLRenderingContext) => {
      const session = sessionRef.current;
      ensureRnThreeShims();
      let toonGradient: THREE.DataTexture | null = null;
      const partMaps: PartMaps = { iris: null, short: null, boots: null };
      let mixer: THREE.AnimationMixer | null = null;
      let idleAction: THREE.AnimationAction | null = null;
      let talkAction: THREE.AnimationAction | null = null;
      let root: THREE.Group | null = null;
      let eyes: MorphTarget[] = [];
      let mouth: MorphTarget[] = [];
      let blinkPhase: 'idle' | 'closing' | 'hold' | 'opening' = 'idle';
      let blinkT0 = 0;
      let nextBlinkAt = performance.now() + BLINK_EVERY_MS;
      let wasSpeaking = false;

      try {
        gl.pixelStorei = (() => {}) as typeof gl.pixelStorei;

        const renderer = createRenderer(gl);
        renderer.setSize(gl.drawingBufferWidth, gl.drawingBufferHeight, false);
        renderer.setClearColor(0x000000, 0);
        renderer.outputColorSpace = THREE.SRGBColorSpace;

        const aspect =
          gl.drawingBufferWidth / Math.max(gl.drawingBufferHeight, 1);
        const scene = new THREE.Scene();
        const camera = new THREE.PerspectiveCamera(32, aspect, 0.05, 100);
        camera.position.set(0, 0.9, 3.4);
        camera.lookAt(0, 0.9, 0);

        scene.add(new THREE.AmbientLight(0xffe8f4, 0.35));
        scene.add(new THREE.HemisphereLight(0xfff5fb, 0x3a2038, 0.45));
        const key = new THREE.DirectionalLight(0xffffff, 2.2);
        key.position.set(3.0, 5.0, 2.0);
        scene.add(key);
        const fill = new THREE.DirectionalLight(0xff7ec8, 0.35);
        fill.position.set(-2.8, 1.2, -1.0);
        scene.add(fill);
        const rim = new THREE.DirectionalLight(0xffc4e8, 0.9);
        rim.position.set(-1.6, 2.2, -3.2);
        scene.add(rim);

        toonGradient = makeToonGradient();
        const [iris, short, boots, gltf] = await Promise.all([
          loadPartTexture(IRIS),
          loadPartTexture(SHORT),
          loadPartTexture(BOOTS),
          loadAvatarGltf(),
        ]);
        if (disposedRef.current || sessionRef.current !== session) return;

        partMaps.iris = iris;
        partMaps.short = short;
        partMaps.boots = boots;

        root = gltf.scene;
        applyGuiltyGearLook(root, toonGradient, partMaps);
        root.rotation.set(0, 0, 0);

        root.updateMatrixWorld(true);
        const box0 = new THREE.Box3().setFromObject(root);
        const size0 = box0.getSize(new THREE.Vector3());
        // Échelle uniforme ; le cadrage caméra gère le fit pieds→tête
        root.scale.setScalar(1.85 / Math.max(size0.y, 0.001));

        scene.add(root);

        eyes = collectMorph(root, 'eyes_closed');
        mouth = collectMorph(root, 'mouth_open');
        setMorph(eyes, 0);
        setMorph(mouth, 0);
        const headBone = findBone(root, /Head$/i);
        const headBaseX = headBone ? headBone.rotation.x : 0;
        const spineBone =
          findBone(root, /Spine$/i) ?? findBone(root, /spine/i);
        const spineBaseZ = spineBone ? spineBone.rotation.z : 0;

        const clips = [...(gltf.animations || [])].sort(
          (a, b) => b.duration - a.duration,
        );
        if (clips.length) {
          mixer = new THREE.AnimationMixer(root);
          const idleRaw =
            pickClip(clips, [/idle/i, /breath/i, /stand/i, /wait/i]) ??
            clips.find((c) => c.duration > 0.5) ??
            clips[0]!;
          const talkRaw = pickClip(clips, [
            /talk/i,
            /speak/i,
            /gesture/i,
            /wave/i,
            /chat/i,
          ]);
          idleAction = mixer
            .clipAction(stripRootTranslation(idleRaw))
            .reset()
            .setLoop(THREE.LoopRepeat, Infinity);
          idleAction.play();
          if (talkRaw && talkRaw !== idleRaw) {
            talkAction = mixer
              .clipAction(stripRootTranslation(talkRaw))
              .reset()
              .setLoop(THREE.LoopRepeat, Infinity);
            talkAction.weight = 0;
            talkAction.play();
          }
          // Pose idle appliquée avant le cadrage (AABB = pieds réels)
          mixer.update(0);
        }

        frameFullBody(camera, root, aspect);

        const clock = new THREE.Clock();
        const baseY = root.position.y;
        const baseRotY = root.rotation.y;
        const baseRotX = root.rotation.x;
        const animate = () => {
          if (disposedRef.current || sessionRef.current !== session) return;
          rafRef.current = requestAnimationFrame(animate);
          const dt = Math.min(0.05, clock.getDelta());
          const t = clock.elapsedTime;
          const now = performance.now();
          const speakingNow = speakingRef.current;

          if (mixer) {
            mixer.update(dt);
            if (talkAction && idleAction) {
              if (speakingNow && !wasSpeaking) {
                idleAction.crossFadeTo(talkAction, 0.22, false);
              } else if (!speakingNow && wasSpeaking) {
                talkAction.crossFadeTo(idleAction, 0.32, false);
              }
            }
          }

          if (root) {
            // Respiration idle ; bounce + geste plus marqués en parole
            const breathAmp = mixer ? 0.005 : 0.012;
            const swayAmp = mixer ? 0.025 : 0.08;
            const talkBounce = speakingNow
              ? Math.sin(t * 10.8) * 0.02 + Math.sin(t * 16.4) * 0.008
              : 0;
            const talkSway = speakingNow
              ? Math.sin(t * 7.4) * 0.045
              : 0;
            const talkNod = speakingNow
              ? Math.sin(t * 9.2) * 0.04
              : 0;
            root.position.y =
              baseY + Math.sin(t * 1.55) * breathAmp + talkBounce;
            root.rotation.y =
              baseRotY +
              Math.sin(t * (mixer ? 0.28 : 0.55)) * swayAmp +
              talkSway;
            root.rotation.x = baseRotX + talkNod;
            if (!mixer) {
              root.rotation.z =
                Math.sin(t * 0.7) * 0.015 +
                (speakingNow ? Math.sin(t * 5.6) * 0.03 : 0);
            } else if (speakingNow) {
              root.rotation.z = Math.sin(t * 5.6) * 0.022;
            } else {
              root.rotation.z = 0;
            }

            // Hochement tête / léger torsage pendant TTS
            if (headBone) {
              headBone.rotation.x =
                headBaseX +
                (speakingNow
                  ? Math.sin(t * 11.5) * 0.09 + Math.sin(t * 18.2) * 0.035
                  : Math.sin(t * 1.2) * 0.012);
            }
            if (spineBone) {
              spineBone.rotation.z =
                spineBaseZ +
                (speakingNow ? Math.sin(t * 6.8) * 0.05 : 0);
            }

            // Re-ancre pieds si le skin dérive hors sol (idle)
            const body = fullBodyBox(root);
            if (!body.isEmpty() && body.min.y < -0.03) {
              root.position.y -= body.min.y;
            }
          }

          // Morph bouche : pattern talk rythmé si speaking (pas d’audio level mobile)
          if (mouth.length) {
            if (speakingNow) {
              const jaw =
                0.32 +
                0.52 * Math.abs(Math.sin(t * 12.8)) +
                0.28 * Math.abs(Math.sin(t * 19.4)) +
                0.12 * Math.abs(Math.sin(t * 27.0));
              setMorph(mouth, Math.min(1, jaw));
            } else {
              setMorph(mouth, 0);
            }
          }

          // Clignement
          if (eyes.length) {
            const interval = speakingNow
              ? BLINK_EVERY_MS * 0.7
              : BLINK_EVERY_MS;
            if (blinkPhase === 'idle' && now >= nextBlinkAt) {
              blinkPhase = 'closing';
              blinkT0 = now;
            } else if (blinkPhase === 'closing') {
              const u = (now - blinkT0) / BLINK_CLOSE_MS;
              setMorph(eyes, Math.min(1, u));
              if (u >= 1) {
                blinkPhase = 'hold';
                blinkT0 = now;
              }
            } else if (blinkPhase === 'hold') {
              setMorph(eyes, 1);
              if (now - blinkT0 >= BLINK_HOLD_MS) {
                blinkPhase = 'opening';
                blinkT0 = now;
              }
            } else if (blinkPhase === 'opening') {
              const u = (now - blinkT0) / BLINK_OPEN_MS;
              setMorph(eyes, Math.max(0, 1 - u));
              if (u >= 1) {
                setMorph(eyes, 0);
                blinkPhase = 'idle';
                nextBlinkAt = now + interval + 600 + Math.random() * 1400;
              }
            }
          }

          wasSpeaking = speakingNow;
          renderer.render(scene, camera);
          gl.endFrameEXP();
        };
        animate();
        if (!disposedRef.current && sessionRef.current === session) {
          setStatus('ready');
        }
      } catch (e) {
        if (sessionRef.current !== session) return;
        const msg = e instanceof Error ? e.message : String(e);
        failSoft(msg);
      }
    },
    [failSoft],
  );

  const wrapStyle = compact ? styles.wrapCompact : styles.wrap;

  if (status === 'fallback') {
    return (
      <View style={[wrapStyle, style]} pointerEvents="none">
        <View style={styles.fallbackPill}>
          <Text style={styles.fallbackText}>3D off · build native</Text>
        </View>
      </View>
    );
  }

  return (
    <View style={[wrapStyle, style]} pointerEvents="none">
      <GLView
        key={glKey}
        style={styles.gl}
        onContextCreate={(gl) => {
          void onContextCreate(gl).catch((e) => {
            const msg = e instanceof Error ? e.message : String(e);
            failSoft(msg);
          });
        }}
      />
      {status === 'loading' ? (
        <Text style={styles.hint}>Avatar 3D…</Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    width: 300,
    height: 560,
    overflow: 'hidden',
    alignItems: 'center',
    justifyContent: 'flex-end',
  },
  wrapCompact: {
    width: 236,
    height: 236,
    overflow: 'hidden',
    alignItems: 'center',
    justifyContent: 'flex-end',
  },
  gl: { ...StyleSheet.absoluteFill },
  hint: {
    position: 'absolute',
    bottom: 4,
    fontSize: 10,
    color: 'rgba(255,255,255,0.7)',
    backgroundColor: 'rgba(0,0,0,0.35)',
    paddingHorizontal: 6,
    paddingVertical: 2,
    overflow: 'hidden',
    borderRadius: 4,
  },
  fallbackPill: {
    marginBottom: 8,
    backgroundColor: 'rgba(0,0,0,0.55)',
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 999,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: 'rgba(255,255,255,0.25)',
  },
  fallbackText: {
    fontSize: 10,
    color: 'rgba(255,255,255,0.75)',
  },
});
