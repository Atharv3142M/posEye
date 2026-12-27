// Level of detail for the streamed point cloud: which COPC octree nodes the camera needs, and how a node's bytes are read.
// A node is needed while its parent is needed and close enough to the eye that its side looks large. The root is always needed.

export type Vec3 = [number, number, number];
export type NodeEntry = [number, number, number, number, number]; // depth, x, y, z, point count

export interface CloudHierarchy {
  center: Vec3;
  halfsize: number;
  nodes: NodeEntry[];
}

export interface CloudPlan {
  /** Loaded nodes to draw now, or a loaded ancestor standing in for a needed node that is still loading. */
  show: string[];
  /** Needed nodes not loaded yet, nearest first. */
  want: string[];
}

// shortcut: refine while a node's side is more than half its distance from the eye, tune on the real viewer's frame rate.
const REFINE = 0.5;

export const keyOf = (d: number, x: number, y: number, z: number): string => `${d}/${x}/${y}/${z}`;

export function parseKey(key: string): [number, number, number, number] {
  const [d, x, y, z] = key.split("/").map(Number);
  return [d, x, y, z];
}

export function nodeCenter(h: CloudHierarchy, d: number, x: number, y: number, z: number): Vec3 {
  const size = (2 * h.halfsize) / 2 ** d;
  return [h.center[0] - h.halfsize + (x + 0.5) * size, h.center[1] - h.halfsize + (y + 0.5) * size, h.center[2] - h.halfsize + (z + 0.5) * size];
}

export function planCloud(h: CloudHierarchy, eye: Vec3, loaded: Set<string>): CloudPlan {
  const present = new Set(h.nodes.map(([d, x, y, z]) => keyOf(d, x, y, z)));
  const needed: { key: string; dist: number }[] = [];
  const stack: [number, number, number, number][] = present.has(keyOf(0, 0, 0, 0)) ? [[0, 0, 0, 0]] : [];
  while (stack.length) {
    const [d, x, y, z] = stack.pop()!;
    const c = nodeCenter(h, d, x, y, z);
    const dist = Math.hypot(c[0] - eye[0], c[1] - eye[1], c[2] - eye[2]);
    needed.push({ key: keyOf(d, x, y, z), dist });
    if ((2 * h.halfsize) / 2 ** d > REFINE * dist) {
      for (let i = 0; i < 8; i++) {
        const cd = [(i & 1), (i >> 1) & 1, (i >> 2) & 1];
        const ck = keyOf(d + 1, 2 * x + cd[0], 2 * y + cd[1], 2 * z + cd[2]);
        if (present.has(ck)) stack.push([d + 1, 2 * x + cd[0], 2 * y + cd[1], 2 * z + cd[2]]);
      }
    }
  }
  const show = new Set<string>();
  const want: { key: string; dist: number }[] = [];
  for (const n of needed) {
    if (loaded.has(n.key)) {
      show.add(n.key);
      continue;
    }
    want.push(n);
    // While this node loads, its nearest loaded ancestor stands in, so the region is not empty.
    let [d, x, y, z] = parseKey(n.key);
    while (d > 0) {
      d -= 1;
      x >>= 1;
      y >>= 1;
      z >>= 1;
      const a = keyOf(d, x, y, z);
      if (loaded.has(a)) {
        show.add(a);
        break;
      }
    }
  }
  want.sort((a, b) => a.dist - b.dist);
  return { show: [...show], want: want.map((n) => n.key) };
}

/** A node's bytes: uint32 count, float32 x y z per point relative to the cloud centre, then uint16 r g b per point.
 * `add` is what to add to those coordinates: the cloud centre, less the model origin the GLB was recentred on. */
export function parseNode(buf: ArrayBuffer, add: Vec3): { positions: Float32Array; colors: Float32Array; count: number } {
  const count = new DataView(buf).getUint32(0, true);
  const xyz = new Float32Array(buf, 4, 3 * count);
  const rgb = new Uint16Array(buf, 4 + 12 * count, 3 * count);
  const positions = new Float32Array(3 * count);
  const colors = new Float32Array(3 * count);
  for (let i = 0; i < 3 * count; i++) {
    positions[i] = xyz[i] + add[i % 3];
    colors[i] = rgb[i] / 65535;
  }
  return { positions, colors, count };
}
