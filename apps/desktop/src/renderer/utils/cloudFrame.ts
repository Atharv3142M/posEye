import type { Object3D } from "three";

/**
 * Places a point-cloud object in the viewer's scene. The GLB mesh is baked with
 * (x, y, z) -> (x, z, -y) (convert.py), so Z-up cloud points need the same rotation
 * or they stand on edge. The offset is the mesh's scene centre.
 */
export function placeCloudObject(obj: Object3D, offset: { x: number; y: number; z: number }, zUp: boolean): void {
  obj.rotation.set(zUp ? -Math.PI / 2 : 0, 0, 0);
  obj.position.set(-offset.x, -offset.y, -offset.z);
}
