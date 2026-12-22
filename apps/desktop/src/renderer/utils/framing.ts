import { Vector3 } from "three";

export const FIT_DIRECTION = new Vector3(0.5, 0.75, 1).normalize();

/** Distance along FIT_DIRECTION at which every corner of a box of this size is inside the view. */
export function fitDistance(size: Vector3, fovDeg: number, aspect: number): number {
  const right = new Vector3(0, 1, 0).cross(FIT_DIRECTION).normalize();
  const up = FIT_DIRECTION.clone().cross(right);
  const tanV = Math.tan((fovDeg * Math.PI) / 360);
  const tanH = tanV * (aspect || 1);
  let distance = 1;
  for (const x of [-0.5, 0.5]) for (const y of [-0.5, 0.5]) for (const z of [-0.5, 0.5]) {
    const corner = new Vector3(size.x * x, size.y * y, size.z * z);
    const sideways = Math.max(Math.abs(corner.dot(right)) / tanH, Math.abs(corner.dot(up)) / tanV);
    distance = Math.max(distance, corner.dot(FIT_DIRECTION) + sideways);
  }
  return distance * 1.08;
}
