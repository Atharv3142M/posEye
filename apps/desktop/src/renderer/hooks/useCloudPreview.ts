import { useEffect } from "react";
import { BufferGeometry, Float32BufferAttribute, Group, Object3D, Points, PointsMaterial, Vector3 } from "three";
import { apiTokenSync } from "../api";
import { placeCloudObject } from "../utils/cloudFrame";
import { toast } from "../components/Toast";
import { applyClipToObject, disposeObjectTree, type ClipBand, type Ref } from "../utils/threeScene";

export type CloudPreviewArgs = {
  cloudUrl?: string | null;
  cloudStreamUrl: string | null;
  modelReady: boolean;
  reloadKey: number;
  cloudGroupRef: Ref<Group | null>;
  cloudVisibleRef: Ref<boolean>;
  modelOffsetRef: Ref<Vector3>;
  isZUpToYUpRef: Ref<boolean>;
  clipRef: Ref<ClipBand>;
  modelBaseYRef: Ref<number>;
  requestRenderRef: Ref<() => void>;
};

/** Shows the single cloud.json point preview when no streamed cloud is set. */
export function useCloudPreview({
  cloudUrl,
  cloudStreamUrl,
  modelReady,
  reloadKey,
  cloudGroupRef,
  cloudVisibleRef,
  modelOffsetRef,
  isZUpToYUpRef,
  clipRef,
  modelBaseYRef,
  requestRenderRef,
}: CloudPreviewArgs): void {
  const applyClip = (obj: Object3D) => applyClipToObject(obj, clipRef.current, modelBaseYRef.current);

  useEffect(() => {
    const group = cloudGroupRef.current;
    if (!group) return;
    group.visible = cloudVisibleRef.current;
    disposeObjectTree(group);
    group.clear();

    if (!cloudUrl || !modelReady || cloudStreamUrl) {
      requestRenderRef.current();
      return;
    }

    const controller = new AbortController();
    const token = apiTokenSync();
    const headers: Record<string, string> = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;

    fetch(cloudUrl, { headers, signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data: { positions?: number[]; colors?: number[]; count?: number; total?: number }) => {
        if (controller.signal.aborted) return;
        const pos = data?.positions;
        if (!Array.isArray(pos) || pos.length < 3) return;
        if (data.total && data.count) toast(`Showing ${data.count.toLocaleString()} of ${data.total.toLocaleString()} points (a sample, not every point)`);

        const geom = new BufferGeometry();
        geom.setAttribute("position", new Float32BufferAttribute(pos, 3));

        // Populate vertex colors from payload or synthesize cyan tint so PointsMaterial({ vertexColors: true }) stays visible.
        let colorArr: Float32Array;
        if (Array.isArray(data.colors) && data.colors.length === pos.length) {
          colorArr = new Float32Array(data.colors);
        } else {
          colorArr = new Float32Array(pos.length);
          for (let i = 0; i < pos.length; i += 3) {
            colorArr[i] = 0.22;
            colorArr[i + 1] = 0.78;
            colorArr[i + 2] = 0.85;
          }
        }
        geom.setAttribute("color", new Float32BufferAttribute(colorArr, 3));

        const points = new Points(geom, new PointsMaterial({ size: 0.25, vertexColors: true }));
        placeCloudObject(points, modelOffsetRef.current, isZUpToYUpRef.current);
        applyClip(points);

        group.add(points);
        group.visible = cloudVisibleRef.current;
        requestRenderRef.current();
      })
      .catch(() => {
        if (!controller.signal.aborted) toast("Could not load the points layer.", "err");
      });

    return () => {
      controller.abort();
    };
  }, [cloudUrl, modelReady, reloadKey]);
}
