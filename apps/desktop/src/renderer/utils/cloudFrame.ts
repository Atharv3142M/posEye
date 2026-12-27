import { Plane, Vector3, type Object3D } from "three";

/**
 * Places a point-cloud object in the viewer's scene. The GLB mesh is baked with
 * (x, y, z) -> (x, z, -y) (convert.py), so Z-up cloud points need the same rotation
 * or they stand on edge. The offset is the mesh's scene centre.
 */
export function placeCloudObject(obj: Object3D, offset: { x: number; y: number; z: number }, zUp: boolean): void {
  obj.rotation.set(zUp ? -Math.PI / 2 : 0, 0, 0);
  obj.position.set(-offset.x, -offset.y, -offset.z);
}

/**
 * Clipping planes for a height band. Heights are scene Y, measured up from the model's
 * lowest point (`base`). Keeps Y between base + low and base + high.
 */
export function clipPlanes(band: { low: number; high: number } | null, base: number): Plane[] {
  if (!band) return [];
  return [
    new Plane(new Vector3(0, 1, 0), -(base + band.low)),
    new Plane(new Vector3(0, -1, 0), base + band.high),
  ];
}

/** True when scene height y is inside the band (or there is no band). Same limits as clipPlanes. */
export function inClipBand(band: { low: number; high: number } | null, base: number, y: number): boolean {
  if (!band) return true;
  return y >= base + band.low && y <= base + band.high;
}
