import { useEffect } from "react";
import { BufferGeometry, Float32BufferAttribute, Group, Matrix4, Object3D, PerspectiveCamera, Points, PointsMaterial, Vector3 } from "three";
import type { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { apiTokenSync } from "../api";
import { keyOf, parseKey, parseNode, planCloud, type CloudHierarchy, type Vec3 } from "../utils/cloudLod";
import { inClipBand, placeCloudObject } from "../utils/cloudFrame";
import { toast } from "../components/Toast";
import type { Vec3Tuple } from "../utils/coords";
import { applyClipToObject, disposeObjectTree, type ClipBand, type Ref } from "../utils/threeScene";

// shortcut: points held on the GPU at once, about 24 bytes each; raise when the frame rate and memory measurements allow.
const CLOUD_POINT_BUDGET = 3_000_000;
const MAX_IN_FLIGHT = 4;

export type StreamedCloudArgs = {
  cloudStreamUrl: string | null;
  modelReady: boolean;
  reloadKey: number;
  onCloudProgress?: (shown: number, total: number) => void;
  cameraRef: Ref<PerspectiveCamera | null>;
  controlsRef: Ref<OrbitControls | null>;
  cloudGroupRef: Ref<Group | null>;
  cloudVisibleRef: Ref<boolean>;
  clipRef: Ref<ClipBand>;
  modelBaseYRef: Ref<number>;
  modelOffsetRef: Ref<Vector3>;
  modelOriginRef: Ref<Vec3Tuple | null>;
  isZUpToYUpRef: Ref<boolean>;
  requestRenderRef: Ref<() => void>;
  cloudUpdate: Ref<(() => void) | null>;
};

/** Streams the point cloud octree nodes the camera needs, as they come into view. */
export function useStreamedCloud({
  cloudStreamUrl,
  modelReady,
  reloadKey,
  onCloudProgress,
  cameraRef,
  controlsRef,
  cloudGroupRef,
  cloudVisibleRef,
  clipRef,
  modelBaseYRef,
  modelOffsetRef,
  modelOriginRef,
  isZUpToYUpRef,
  requestRenderRef,
  cloudUpdate,
}: StreamedCloudArgs): void {
  const applyClip = (obj: Object3D) => applyClipToObject(obj, clipRef.current, modelBaseYRef.current);

  useEffect(() => {
    const group = cloudGroupRef.current;
    if (!group) return;
    group.visible = cloudVisibleRef.current;
    disposeObjectTree(group);
    group.clear();
    if (!cloudStreamUrl || !modelReady) {
      requestRenderRef.current();
      return;
    }

    const controller = new AbortController();
    const headers: Record<string, string> = {};
    const token = apiTokenSync();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const loaded = new Map<string, Points>();
    const shown = new Set<string>();
    const inFlight = new Set<string>();
    let hier: CloudHierarchy | null = null;
    let counts = new Map<string, number>();
    let total = 0;
    let reserved = 0; // points loaded or being loaded, against the budget
    let failedOnce = false;
    let lastShown = -1;
    // Points inside the height band, per loaded node; recounted only when the band or the model's base changes.
    let countedBand = "";
    const inBand = new Map<string, number>();
    const shownInBand = (k: string, p: Points, band: { low: number; high: number } | null, base: number): number => {
      if (!band) return p.userData.count;
      const key = `${band.low}:${band.high}:${base}`;
      if (key !== countedBand) { countedBand = key; inBand.clear(); }
      let n = inBand.get(k);
      if (n === undefined) {
        const attr = p.geometry.getAttribute("position");
        const v = new Vector3();
        p.updateWorldMatrix(true, false);
        n = 0;
        for (let i = 0; i < attr.count; i++) {
          v.fromBufferAttribute(attr, i).applyMatrix4(p.matrixWorld);
          if (inClipBand(band, base, v.y)) n++;
        }
        inBand.set(k, n);
      }
      return n;
    };

    // The GLB is recentred on the model origin: model point p sits at p - origin in the GLB, then at -modelOffset in the scene.
    const o = modelOriginRef.current;
    const origin: Vec3 = o ? [o[0], o[1], o[2]] : [0, 0, 0];
    const frame = new Object3D();
    placeCloudObject(frame, modelOffsetRef.current, isZUpToYUpRef.current);
    frame.updateMatrixWorld(true);
    const toModel = new Matrix4().copy(frame.matrixWorld).invert();

    const update = () => {
      const cam = cameraRef.current;
      if (!hier || !cam || controller.signal.aborted) return;
      const eye = cam.position.clone().applyMatrix4(toModel);
      const plan = planCloud(hier, [eye.x + origin[0], eye.y + origin[1], eye.z + origin[2]], new Set(loaded.keys()));
      const wanted = new Set(plan.show);
      for (const k of [...shown]) {
        if (!wanted.has(k)) {
          group.remove(loaded.get(k)!);
          shown.delete(k);
        }
      }
      let shownPoints = 0;
      for (const k of plan.show) {
        const p = loaded.get(k);
        if (!p) continue;
        shownPoints += shownInBand(k, p, clipRef.current, modelBaseYRef.current);
        if (!shown.has(k)) {
          group.add(p);
          shown.add(k);
        }
      }
      for (const k of plan.want) {
        if (inFlight.size >= MAX_IN_FLIGHT) break;
        if (loaded.has(k) || inFlight.has(k)) continue;
        if (reserved + (counts.get(k) ?? 0) > CLOUD_POINT_BUDGET) continue; // farther nodes wait for room
        load(k);
      }
      (window as unknown as { __posEyeCloud?: unknown }).__posEyeCloud = { shownPoints, totalPoints: total, nodes: shown.size, loadedNodes: loaded.size };
      if (shownPoints !== lastShown) {
        lastShown = shownPoints;
        onCloudProgress?.(shownPoints, total);
      }
      requestRenderRef.current();
    };

    cloudUpdate.current = update;
    const load = (key: string) => {
      const count = counts.get(key) ?? 0;
      inFlight.add(key);
      reserved += count;
      const [d, x, y, z] = parseKey(key);
      fetch(`${cloudStreamUrl}/${d}/${x}/${y}/${z}`, { headers, signal: controller.signal })
        .then((res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return res.arrayBuffer();
        })
        .then((buf) => {
          inFlight.delete(key);
          if (controller.signal.aborted || !hier) return;
          const h = hier;
          const { positions, colors, count: n } = parseNode(buf, [h.center[0] - origin[0], h.center[1] - origin[1], h.center[2] - origin[2]]);
          const geom = new BufferGeometry();
          geom.setAttribute("position", new Float32BufferAttribute(positions, 3));
          geom.setAttribute("color", new Float32BufferAttribute(colors, 3));
          const points = new Points(geom, new PointsMaterial({ size: 0.25, vertexColors: true }));
          points.userData.count = n;
          applyClip(points);
          placeCloudObject(points, modelOffsetRef.current, isZUpToYUpRef.current);
          loaded.set(key, points);
          update();
        })
        .catch(() => {
          inFlight.delete(key);
          reserved -= count;
          if (!controller.signal.aborted && !failedOnce) {
            failedOnce = true;
            toast("Could not load part of the point cloud.", "err");
          }
        });
    };

    fetch(`${cloudStreamUrl}/hierarchy`, { headers, signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data: CloudHierarchy) => {
        if (controller.signal.aborted) return;
        hier = data;
        counts = new Map(data.nodes.map(([d, x, y, z, n]) => [keyOf(d, x, y, z), n]));
        total = data.nodes.reduce((sum, node) => sum + node[4], 0);
        update();
      })
      .catch(() => {
        if (!controller.signal.aborted) toast("Could not load the points layer.", "err");
      });

    const controls = controlsRef.current;
    controls?.addEventListener("change", update);
    return () => {
      controller.abort();
      controls?.removeEventListener("change", update);
      for (const p of loaded.values()) {
        p.geometry.dispose();
        (p.material as PointsMaterial).dispose();
      }
      group.clear();
    };
  }, [cloudStreamUrl, modelReady, reloadKey]);
}
