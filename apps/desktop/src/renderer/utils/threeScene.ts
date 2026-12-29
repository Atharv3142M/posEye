import { Mesh, type Object3D } from "three";
import { clipPlanes } from "./cloudFrame";

export type Ref<T> = { current: T };
export type ClipBand = { low: number; high: number } | null;

/** Frees the geometry, textures and materials under an object. */
export function disposeObjectTree(obj: any) {
  if (!obj) return;
  obj.traverse((child: any) => {
    if (child.geometry) child.geometry.dispose();
    if (child.material) {
      if (Array.isArray(child.material)) {
        child.material.forEach((m: any) => {
          m.map?.dispose();
          m.dispose();
        });
      } else {
        child.material.map?.dispose();
        child.material.dispose();
      }
    }
  });
}

/** Sets the height-band clipping planes on every material under obj. */
export function applyClipToObject(obj: Object3D, clip: ClipBand, base: number) {
  const planes = clipPlanes(clip, base);
  obj.traverse((o) => {
    const mats = (o as Mesh).material;
    if (!mats) return;
    for (const m of Array.isArray(mats) ? mats : [mats]) m.clippingPlanes = planes;
  });
}
