import { useEffect } from "react";
import { Box3, BufferGeometry, Float32BufferAttribute, Group, PerspectiveCamera, Points, PointsMaterial, Scene, Vector3 } from "three";
import { inClipBand } from "../utils/cloudFrame";
import type { PointSelection } from "../components/ThreeViewer";
import type { ClipBand, Ref } from "../utils/threeScene";

export type PointSelectionArgs = {
  canvasRef: Ref<HTMLCanvasElement | null>;
  cameraRef: Ref<PerspectiveCamera | null>;
  cloudGroupRef: Ref<Group | null>;
  sceneRef: Ref<Scene | null>;
  selectModeRef: Ref<boolean>;
  onSelectionRef: Ref<((s: PointSelection | null) => void) | undefined>;
  requestRenderRef: Ref<() => void>;
  clipRef: Ref<ClipBand>;
  modelBaseYRef: Ref<number>;
  modelReady: boolean;
  reloadKey: number;
};

/** Box selection: a box dragged on screen picks the visible (not clipped) points inside it. */
export function usePointSelection({
  canvasRef,
  cameraRef,
  cloudGroupRef,
  sceneRef,
  selectModeRef,
  onSelectionRef,
  requestRenderRef,
  clipRef,
  modelBaseYRef,
  modelReady,
  reloadKey,
}: PointSelectionArgs): void {
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let start: { x: number; y: number } | null = null;
    let highlight: Points | null = null;
    const clear = () => {
      if (highlight) {
        sceneRef.current?.remove(highlight);
        highlight.geometry.dispose();
        (highlight.material as PointsMaterial).dispose();
        highlight = null;
      }
      onSelectionRef.current?.(null);
      requestRenderRef.current();
    };
    const pick = (x0: number, y0: number, x1: number, y1: number) => {
      const cam = cameraRef.current;
      const group = cloudGroupRef.current;
      const scene = sceneRef.current;
      if (!cam || !group || !scene) return;
      const rect = canvas.getBoundingClientRect();
      const ndc = (x: number, y: number) => [((x - rect.left) / rect.width) * 2 - 1, -((y - rect.top) / rect.height) * 2 + 1];
      // Screen y runs down and NDC y runs up, so take each axis' min and max after converting both corners.
      const [p0x, p0y] = ndc(x0, y0);
      const [p1x, p1y] = ndc(x1, y1);
      const [ax, bx] = [Math.min(p0x, p1x), Math.max(p0x, p1x)];
      const [ay, by] = [Math.min(p0y, p1y), Math.max(p0y, p1y)];
      const base = modelBaseYRef.current;
      const band = clipRef.current;
      const found: number[] = [];
      const v = new Vector3();
      group.updateMatrixWorld(true);
      for (const child of group.children) {
        if (!(child instanceof Points) || !child.visible) continue;
        const attr = child.geometry.getAttribute("position");
        for (let i = 0; i < attr.count; i++) {
          v.fromBufferAttribute(attr, i).applyMatrix4(child.matrixWorld);
          if (!inClipBand(band, base, v.y)) continue;
          const p = v.clone().project(cam);
          if (p.z > 1 || p.x < ax || p.x > bx || p.y < ay || p.y > by) continue;
          found.push(v.x, v.y, v.z);
        }
      }
      if (highlight) {
        scene.remove(highlight);
        highlight.geometry.dispose();
        (highlight.material as PointsMaterial).dispose();
      }
      if (found.length === 0) {
        highlight = null;
        onSelectionRef.current?.({ count: 0, size: { x: 0, y: 0, z: 0 }, heights: { low: 0, high: 0 } });
        requestRenderRef.current();
        return;
      }
      const geom = new BufferGeometry();
      geom.setAttribute("position", new Float32BufferAttribute(found, 3));
      highlight = new Points(geom, new PointsMaterial({ size: 0.6, color: 0xff3b30 }));
      scene.add(highlight);
      const box = new Box3().setFromBufferAttribute(geom.getAttribute("position") as Float32BufferAttribute);
      const size = box.getSize(new Vector3());
      onSelectionRef.current?.({
        count: found.length / 3,
        size: { x: size.x, y: size.y, z: size.z },
        heights: { low: box.min.y - base, high: box.max.y - base },
      });
      requestRenderRef.current();
    };
    const onDown = (ev: PointerEvent) => {
      if (!selectModeRef.current || ev.button !== 0) return;
      start = { x: ev.clientX, y: ev.clientY };
    };
    const onUp = (ev: PointerEvent) => {
      if (!start) return;
      const from = start;
      start = null;
      if (Math.hypot(ev.clientX - from.x, ev.clientY - from.y) < 4) return clear();
      pick(from.x, from.y, ev.clientX, ev.clientY);
    };
    canvas.addEventListener("pointerdown", onDown);
    canvas.addEventListener("pointerup", onUp);
    return () => {
      canvas.removeEventListener("pointerdown", onDown);
      canvas.removeEventListener("pointerup", onUp);
      clear();
    };
  }, [modelReady, reloadKey]);
}
