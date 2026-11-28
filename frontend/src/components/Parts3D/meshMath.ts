import * as THREE from "three";

export type BBoxInfo = {
  size: { x: number; y: number; z: number };
  center: { x: number; y: number; z: number };
};

export function computeBBox(root: THREE.Object3D): BBoxInfo {
  const box = new THREE.Box3().setFromObject(root);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);
  return {
    size: { x: size.x, y: size.y, z: size.z },
    center: { x: center.x, y: center.y, z: center.z },
  };
}

export function formatMm(n: number): string {
  if (!Number.isFinite(n)) return "—";
  if (Math.abs(n) >= 100) return `${n.toFixed(1)}`;
  return `${n.toFixed(2)}`;
}
