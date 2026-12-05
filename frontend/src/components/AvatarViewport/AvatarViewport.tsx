import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OutlineEffect } from "three/examples/jsm/effects/OutlineEffect.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { getSpeechLevel, isSpeaking } from "../../api/voice";

const GLB_URL = `/avatar/sindia.glb?v=14`;
const IRIS_URL = `/avatar/sindia_iris.png?v=1`;
const SHORT_URL = `/avatar/sindia_short.png?v=1`;
const BOOTS_URL = `/avatar/sindia_boots.png?v=1`;
const BLINK_EVERY_MS = 3200;
const BLINK_CLOSE_MS = 90;
const BLINK_HOLD_MS = 70;
const BLINK_OPEN_MS = 110;

/** Rose cheveux = teinte Blender (screenshot). */
const PINK_HAIR = 0xc858aa;
const PINK_HAIR_DEEP = 0xa04088;
/** Rose accent d’origine (cravate, trim, sourcils). */
const PINK_ACCENT = 0xe91e8c;
const SKIN = 0xc88e6e;
const SHIRT = 0xf7f5f8;
const DARK = 0x121216;
const EYE_WHITE = 0xffffff;

type MorphTarget = {
  mesh: THREE.Mesh;
  index: number;
};

function matLooksOutline(matNames: string[]): boolean {
  return (
    matNames.length > 0 &&
    matNames.every((n) => n.includes("outline"))
  );
}

function collectMorph(root: THREE.Object3D, key: string): MorphTarget[] {
  const out: MorphTarget[] = [];
  root.traverse((obj) => {
    if (!(obj instanceof THREE.Mesh) || !obj.visible) return;
    const dict = obj.morphTargetDictionary;
    const infl = obj.morphTargetInfluences;
    if (!dict || !infl) return;
    const idx = dict[key];
    if (typeof idx === "number") out.push({ mesh: obj, index: idx });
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

const PART_COLOR: Record<string, number> = {
  Body: SKIN,
  "Body.001": SKIN,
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

/** Gradient cel-shade GG — bandes dures, ombre teintée rose (pas de gris). */
function makeToonGradient(): THREE.DataTexture {
  const data = new Uint8Array([
    70, 45, 72, 255, // ombre profonde
    110, 75, 105, 255, // ombre mid
    185, 155, 175, 255, // lit
    255, 245, 255, 255, // highlight
  ]);
  const tex = new THREE.DataTexture(data, 4, 1);
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestFilter;
  tex.needsUpdate = true;
  return tex;
}

/** three r187 a retiré morphTargets/morphNormals des types Material.
 *  L’assignation reste inoffensive et garde le lip-sync si le runtime les lit. */
type MorphMaterial = THREE.Material & {
  morphTargets?: boolean;
  morphNormals?: boolean;
};

function enableMorphs(mat: THREE.Material, normals: boolean) {
  const m = mat as MorphMaterial;
  m.morphTargets = true;
  if (normals) m.morphNormals = true;
}

function partNameOf(obj: THREE.Object3D): string {
  let cur: THREE.Object3D | null = obj;
  while (cur) {
    const n: string = cur.name || "";
    if (PART_COLOR[n]) return n;
    const bare = n.replace(/\.\d+$/, "");
    if (PART_COLOR[bare]) return bare;
    const m = n.match(/^(Body|Hair|Hoodie|Boots|Eyes|Short|Socks|Necktie)/i);
    if (m) return m[1]!;
    cur = cur.parent;
  }
  return obj.name || "";
}

function isOutlineMesh(_obj: THREE.Mesh, matNames: string[]): boolean {
  // Ne pas se fier au suffixe `_1` : Blender split aussi PinkTrim / 2e material.
  return matLooksOutline(matNames);
}

/**
 * Style Guilty Gear : MeshToon + OutlineEffect (traits).
 * Yeux : texture iris/pupille rose (#C858AA / #E91E8C).
 * Les meshes outline Blender (*_1) sont masqués — le trait vient d’OutlineEffect.
 */
type PartMaps = {
  iris?: THREE.Texture | null;
  short?: THREE.Texture | null;
  boots?: THREE.Texture | null;
};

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
    const matNames = srcMats.map((m) => String(m?.name || "").toLowerCase());
    const part = partNameOf(obj);
    const baseHex =
      PART_COLOR[part] ?? PART_COLOR[part.replace(/\.\d+$/, "")] ?? SKIN;

    if (isOutlineMesh(obj, matNames)) {
      obj.visible = false;
      return;
    }

    const first = srcMats[0];
    const raw = String(first?.name || "");
    const name = raw.toLowerCase().replace(/\.\d+$/, "");
    let hex = baseHex;
    if (name in MAT_COLOR) hex = MAT_COLOR[name]!;
    if (/^Eyes$/i.test(part) || name.includes("eyes")) hex = EYE_WHITE;
    if (/^Hair/i.test(part) || name.includes("hair")) {
      hex = PINK_HAIR;
    }
    if (
      /^Necktie$/i.test(part) ||
      name.includes("pinkaccent") ||
      name.includes("pinktrim")
    ) {
      hex = PINK_ACCENT;
    }

    const isEyes = /^Eyes$/i.test(part);
    const isHair = /^Hair/i.test(part) || name.includes("hair");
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
      // Requis pour eyes_closed / mouth_open après remplacement de mat
      if (hasMorphs) {
        enableMorphs(mat, false);
      }
      mat.userData.outlineParameters = { visible: false };
      obj.material = mat;
      obj.scale.multiplyScalar(1.45);
      obj.renderOrder = 2;
    } else if (isHair) {
      // Cheveux toon (réagit à la key) — couleur saturée, pas MeshBasic plat
      const mat = new THREE.MeshToonMaterial({
        color: PINK_HAIR,
        gradientMap,
        side: THREE.DoubleSide,
      });
      if (hasMorphs) {
        enableMorphs(mat, true);
      }
      mat.userData.outlineParameters = {
        thickness: 0.005,
        color: [0.04, 0.04, 0.05],
        alpha: 1,
        visible: true,
        keepAlive: true,
      };
      obj.material = mat;
    } else {
      const mat = new THREE.MeshToonMaterial({
        color: hex,
        map: partMap ?? null,
        gradientMap,
        side: THREE.DoubleSide,
      });
      // Body porte mouth_open — sans ça le lip-sync est invisible
      if (hasMorphs) {
        enableMorphs(mat, true);
      }
      mat.userData.outlineParameters = {
        thickness: 0.0035,
        color: [0.04, 0.04, 0.05],
        alpha: 1,
        visible: true,
        keepAlive: true,
      };
      obj.material = mat;
    }
    obj.castShadow = false;
    obj.receiveShadow = false;
    obj.frustumCulled = false;
  });
}

/** Bbox réel via os (le Box3 géométrie ignore le skinning). */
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
 * Recale le root pour que les pieds/hips animés soient dans le cadre,
 * puis place la caméra en plan buste.
 */
function frameSkinnedPortrait(
  camera: THREE.PerspectiveCamera,
  root: THREE.Object3D,
) {
  root.updateMatrixWorld(true);
  const box = skeletonBox(root);
  if (box.isEmpty()) {
    // fallback géométrie
    const g = new THREE.Box3().setFromObject(root);
    if (g.isEmpty()) return;
    const c = g.getCenter(new THREE.Vector3());
    root.position.sub(c);
    root.position.y -= new THREE.Box3().setFromObject(root).min.y;
    root.updateMatrixWorld(true);
  } else {
    const center = box.getCenter(new THREE.Vector3());
    root.position.x += -center.x;
    root.position.z += -center.z;
    root.position.y += -box.min.y;
    root.updateMatrixWorld(true);
  }

  const box2 = skeletonBox(root);
  const size = box2.isEmpty()
    ? new THREE.Box3().setFromObject(root).getSize(new THREE.Vector3())
    : box2.getSize(new THREE.Vector3());
  const h = Math.max(size.y, 0.8);

  const head = findBone(root, /Head$/i);
  const headY = head
    ? head.getWorldPosition(new THREE.Vector3()).y
    : h * 0.85;
  const faceY = headY - h * 0.05;
  // Caméra plus proche → skin plus grand dans le viewport
  const dist = Math.max(2.0, h * 1.15, size.x * 1.45);

  camera.fov = 26;
  camera.position.set(0, faceY, dist);
  camera.near = 0.05;
  camera.far = Math.max(80, dist * 12);
  camera.lookAt(0, faceY - 0.06, 0);
  camera.updateProjectionMatrix();
}

/** Retire la translation racine (hips) de la clip pour éviter le décalage hors champ. */
function stripRootTranslation(clip: THREE.AnimationClip): THREE.AnimationClip {
  const tracks = clip.tracks.filter((t) => {
    const n = t.name.toLowerCase();
    // garder rotations hips ; virer position hips (root motion)
    if (n.includes("hips") && n.includes("position")) return false;
    return true;
  });
  return new THREE.AnimationClip(clip.name, clip.duration, tracks);
}

type Props = {
  busy?: boolean;
  className?: string;
};

export function AvatarViewport({ busy = false, className = "" }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const busyRef = useRef(busy);
  busyRef.current = busy;

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const w = Math.max(host.clientWidth || 0, 200);
    const h = Math.max(host.clientHeight || 0, 160);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xc8c8ce);
    const camera = new THREE.PerspectiveCamera(28, w / h, 0.05, 80);
    camera.position.set(0, 1.4, 2.8);
    camera.lookAt(0, 1.25, 0);

    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: false,
      powerPreference: "low-power",
    });
    renderer.setClearColor(0xc8c8ce, 1);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    host.appendChild(renderer.domElement);

    // Contours anime / Guilty Gear
    const outline = new OutlineEffect(renderer, {
      defaultThickness: 0.0038,
      defaultColor: [0.05, 0.05, 0.06],
      defaultAlpha: 1,
      defaultKeepAlive: true,
    });

    // Éclairage GG : ambient bas + key latérale forte (bandes MeshToon lisibles)
    scene.add(new THREE.AmbientLight(0xffe8f4, 0.18));
    scene.add(new THREE.HemisphereLight(0xfff5fb, 0x3a2038, 0.35));
    const key = new THREE.DirectionalLight(0xffffff, 2.6);
    key.position.set(3.2, 5.2, 2.0);
    key.castShadow = false;
    scene.add(key);
    const fill = new THREE.DirectionalLight(0xff7ec8, 0.28);
    fill.position.set(-3.0, 1.2, -1.0);
    scene.add(fill);
    const rim = new THREE.DirectionalLight(0xffc4e8, 1.1);
    rim.position.set(-1.8, 2.4, -3.5);
    scene.add(rim);
    const kick = new THREE.DirectionalLight(0xffffff, 0.55);
    kick.position.set(1.2, 0.4, 3.5);
    scene.add(kick);

    const toonGradient = makeToonGradient();

    let root: THREE.Object3D | null = null;
    let eyes: MorphTarget[] = [];
    let mouth: MorphTarget[] = [];
    let mixer: THREE.AnimationMixer | null = null;
    let disposed = false;
    let raf = 0;
    let lastNow = performance.now();
    let blinkPhase: "idle" | "closing" | "hold" | "opening" = "idle";
    let blinkT0 = 0;
    let nextBlinkAt = performance.now() + BLINK_EVERY_MS;
    let framed = false;

    const partMaps: PartMaps = { iris: null, short: null, boots: null };
    const texLoader = new THREE.TextureLoader();
    const patchPartMap = (partRe: RegExp, tex: THREE.Texture) => {
      if (!root) return;
      root.traverse((obj) => {
        if (!(obj instanceof THREE.Mesh)) return;
        if (!partRe.test(partNameOf(obj))) return;
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of mats) {
          if (
            m instanceof THREE.MeshBasicMaterial ||
            m instanceof THREE.MeshToonMaterial
          ) {
            m.map = tex;
            m.needsUpdate = true;
          }
        }
      });
    };
    const loadPartTex = (
      url: string,
      key: keyof PartMaps,
      partRe: RegExp,
    ) => {
      texLoader.load(
        url,
        (tex) => {
          if (disposed) {
            tex.dispose();
            return;
          }
          tex.colorSpace = THREE.SRGBColorSpace;
          tex.anisotropy = renderer.capabilities.getMaxAnisotropy();
          tex.needsUpdate = true;
          partMaps[key] = tex;
          patchPartMap(partRe, tex);
        },
        undefined,
        (err) => console.warn(`[AvatarViewport] ${key} load failed`, err),
      );
    };
    loadPartTex(IRIS_URL, "iris", /^Eyes$/i);
    loadPartTex(SHORT_URL, "short", /^Short$/i);
    loadPartTex(BOOTS_URL, "boots", /^Boots$/i);

    let baseRootY = 0;
    let baseRootRotY = 0;
    let talkHead: THREE.Bone | null = null;
    let talkSpine: THREE.Bone | null = null;
    let headBaseX = 0;
    let spineBaseZ = 0;

    const loader = new GLTFLoader();
    loader.load(
      GLB_URL,
      (gltf) => {
        if (disposed) return;
        root = gltf.scene;
        applyGuiltyGearLook(root, toonGradient, partMaps);
        root.rotation.set(0, 0, 0);

        // Échelle approximative sur bbox géométrie (bind) — skin plus imposant
        root.updateMatrixWorld(true);
        const box0 = new THREE.Box3().setFromObject(root);
        const size0 = box0.getSize(new THREE.Vector3());
        root.scale.setScalar(2.05 / Math.max(size0.y, 0.001));

        scene.add(root);
        eyes = collectMorph(root, "eyes_closed");
        mouth = collectMorph(root, "mouth_open");
        setMorph(eyes, 0);
        setMorph(mouth, 0);
        if (!mouth.length) {
          console.warn(
            "[AvatarViewport] aucun morph mouth_open visible — lip-sync inactif",
          );
        } else {
          console.info(
            `[AvatarViewport] lip-sync mouth_open natif sur ${mouth.length} mesh(es)`,
          );
        }

        if (gltf.animations?.length && !reduced) {
          mixer = new THREE.AnimationMixer(root);
          const clips = [...gltf.animations].sort(
            (a, b) => b.duration - a.duration,
          );
          const raw =
            clips.find((c) => /idle/i.test(c.name) && c.duration > 0.5) ??
            clips.find((c) => c.duration > 0.5) ??
            clips[0]!;
          const clip = stripRootTranslation(raw);
          mixer.clipAction(clip).reset().setLoop(THREE.LoopRepeat, Infinity).play();
          mixer.update(0);
        }

        frameSkinnedPortrait(camera, root);
        framed = true;
        baseRootY = root.position.y;
        baseRootRotY = root.rotation.y;
        talkHead = findBone(root, /Head$/i);
        talkSpine =
          findBone(root, /Spine$/i) ?? findBone(root, /spine/i);
        if (talkHead) headBaseX = talkHead.rotation.x;
        if (talkSpine) spineBaseZ = talkSpine.rotation.z;
      },
      undefined,
      (err) => {
        console.warn("[AvatarViewport] GLB load failed", err);
      },
    );

    const onResize = () => {
      if (!host) return;
      const nw = Math.max(host.clientWidth || 0, 1);
      const nh = Math.max(host.clientHeight || 0, 1);
      camera.aspect = nw / nh;
      camera.updateProjectionMatrix();
      renderer.setSize(nw, nh, false);
      outline.setSize(nw, nh);
    };
    const ro = new ResizeObserver(onResize);
    ro.observe(host);

    const tick = (now: number) => {
      if (disposed) return;
      raf = requestAnimationFrame(tick);
      const dt = Math.min(0.05, (now - lastNow) / 1000);
      lastNow = now;
      const t = now / 1000;

      if (mixer) mixer.update(dt);

      const level = getSpeechLevel();
      const speakingNow = isSpeaking() || level > 0.03;
      const speakAmp = speakingNow
        ? Math.max(0.4, Math.min(1, level * 1.35 + 0.35))
        : 0;

      // Re-ancre Y si le skin dérive encore (hips)
      if (root && framed) {
        const box = skeletonBox(root);
        if (!box.isEmpty() && Math.abs(box.min.y) > 0.05) {
          root.position.y -= box.min.y;
          baseRootY = root.position.y;
        }

        // Geste corps pendant la parole (bounce + balancement)
        if (!reduced) {
          const breath = Math.sin(t * 1.6) * 0.006;
          const bounce =
            speakAmp *
            (Math.sin(t * 10.5) * 0.014 + Math.sin(t * 16.8) * 0.006);
          root.position.y = baseRootY + breath + bounce;
          root.rotation.y =
            baseRootRotY +
            Math.sin(t * 0.35) * 0.03 +
            speakAmp * Math.sin(t * 7.2) * 0.055;
          root.rotation.z = speakAmp * Math.sin(t * 5.4) * 0.028;
          root.rotation.x = speakAmp * Math.sin(t * 8.8) * 0.032;

          if (talkHead) {
            talkHead.rotation.x =
              headBaseX +
              Math.sin(t * 1.3) * 0.015 +
              speakAmp *
                (Math.sin(t * 11.2) * 0.1 + Math.sin(t * 17.5) * 0.04);
          }
          if (talkSpine) {
            talkSpine.rotation.z =
              spineBaseZ + speakAmp * Math.sin(t * 6.4) * 0.055;
          }
        }
      }

      // Lip-sync : mouth_open amplifié pour lecture nette pendant TTS
      if (mouth.length) {
        let jaw = 0;
        if (level > 0.015) {
          jaw = Math.min(1, Math.pow(level, 0.72) * 1.25 + 0.08);
        } else if (speakingNow) {
          // Fallback rythme si amplitude audio faible
          jaw =
            0.28 +
            0.48 * Math.abs(Math.sin(t * 13.0)) +
            0.22 * Math.abs(Math.sin(t * 20.5));
        }
        setMorph(mouth, Math.min(1, jaw));
      }

      if (!reduced && eyes.length) {
        const interval =
          busyRef.current || speakingNow
            ? BLINK_EVERY_MS * 0.7
            : BLINK_EVERY_MS;
        if (blinkPhase === "idle" && now >= nextBlinkAt) {
          blinkPhase = "closing";
          blinkT0 = now;
        } else if (blinkPhase === "closing") {
          const u = (now - blinkT0) / BLINK_CLOSE_MS;
          setMorph(eyes, Math.min(1, u));
          if (u >= 1) {
            blinkPhase = "hold";
            blinkT0 = now;
          }
        } else if (blinkPhase === "hold") {
          setMorph(eyes, 1);
          if (now - blinkT0 >= BLINK_HOLD_MS) {
            blinkPhase = "opening";
            blinkT0 = now;
          }
        } else if (blinkPhase === "opening") {
          const u = (now - blinkT0) / BLINK_OPEN_MS;
          setMorph(eyes, Math.max(0, 1 - u));
          if (u >= 1) {
            setMorph(eyes, 0);
            blinkPhase = "idle";
            nextBlinkAt = now + interval + 600 + Math.random() * 1400;
          }
        }
      }

      outline.render(scene, camera);
    };
    raf = requestAnimationFrame(tick);

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.dispose();
      toonGradient.dispose();
      partMaps.iris?.dispose();
      partMaps.short?.dispose();
      partMaps.boots?.dispose();
      if (root) {
        root.traverse((o) => {
          if (o instanceof THREE.Mesh) {
            o.geometry?.dispose();
            const mats = Array.isArray(o.material) ? o.material : [o.material];
            for (const m of mats) m?.dispose?.();
          }
        });
      }
      if (renderer.domElement.parentNode === host) {
        host.removeChild(renderer.domElement);
      }
    };
  }, []);

  return (
    <div
      ref={hostRef}
      className={`chat-avatar${className ? ` ${className}` : ""}`}
      aria-hidden="true"
    />
  );
}
