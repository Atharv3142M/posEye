import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import {
  AmbientLight,
  Box3,
  BufferGeometry,
  DirectionalLight,
  DoubleSide,
  Float32BufferAttribute,
  GridHelper,
  Group,
  Line,
  LineBasicMaterial,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PerspectiveCamera,
  Plane,
  PlaneGeometry,
  Points,
  PointsMaterial,
  Raycaster,
  RingGeometry,
  Scene,
  SphereGeometry,
  Texture,
  TextureLoader,
  Vector2,
  Vector3,
  WebGLRenderer,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/examples/jsm/loaders/DRACOLoader.js";
import { apiTokenSync } from "../api";
import { keyOf, parseKey, parseNode, planCloud, type CloudHierarchy, type Vec3 } from "../utils/cloudLod";
import { clipPlanes, inClipBand, placeCloudObject } from "../utils/cloudFrame";
import { toast } from "./Toast";
import {
  extractCesiumRtcCenter,
  lookDirection,
  scenePointToSource,
  shouldApplyZUpToYUp,
  sourceToScene,
  type ModelTransform,
  type Vec3Tuple,
} from "../utils/coords";
import { FIT_DIRECTION, fitDistance } from "../utils/framing";
import { resolveDracoDecoderPath } from "../utils/draco";
import { formatPosition, type ViewTarget, type XY } from "../utils/map";

export type MeasureResult = {
  distance: number;
  a: Vector3;
  b: Vector3;
  worldA?: Vector3;
  worldB?: Vector3;
} | null;

export type ModelStats = {
  vertices: number;
  triangles: number;
  bbox?: {
    min: { x: number; y: number; z: number };
    max: { x: number; y: number; z: number };
    size: { x: number; y: number; z: number };
  };
};

export type ModelLoadPhase =
  | "idle"
  | "initializing"
  | "fetching"
  | "parsing"
  | "decoding"
  | "uploading"
  | "framing"
  | "rendering"
  | "loaded"
  | "failed";

export type PointSelection = {
  count: number;
  /** Extent of the selected points, in metres in the model frame, and their lowest and highest height above the model base. */
  size: { x: number; y: number; z: number };
  heights: { low: number; high: number };
};

export interface ThreeViewerHandle {
  resetCamera: () => void;
  /** The camera position and what it looks at, in scene coordinates (valid for this model's load). */
  getView: () => { pos: Vec3; target: Vec3 } | null;
  setView: (view: { pos: Vec3; target: Vec3 }) => void;
  clearMeasurements: () => void;
  takeScreenshot: () => string | null;
  /** Centre of the model in its own coordinates, or null when its axes are not east, north and up. */
  modelCentre: () => XY | null;
  /** Moves the view to a place given in the project's coordinates and marks it. False when the model does not reach it. */
  show: (target: ViewTarget) => boolean;
  clearMark: () => void;
  requestRender: () => void;
}

interface ThreeViewerProps {
  modelUrl: string | null;
  reloadKey?: number;
  modelTransform?: ModelTransform | null;
  meshVisible: boolean;
  clip?: { low: number; high: number } | null;
  cloudUrl?: string | null;
  /** Base URL of the streamed cloud (hierarchy and nodes); used instead of cloudUrl when set. */
  cloudStreamUrl?: string | null;
  onCloudProgress?: (shown: number, total: number) => void;
  cloudVisible?: boolean;
  /** Drag a box on the screen to select the points inside it. */
  selectMode?: boolean;
  onSelection?: (s: PointSelection | null) => void;
  measuring: boolean;
  wireframe?: boolean;
  showOrtho?: boolean;
  orthoUrl?: string | null;
  modelReady?: boolean;
  /** What to add to the model's coordinates to get the project's, once known. */
  shift?: XY | null;
  unit?: string;
  onPick?: (at: XY, height: number) => void;
  onCoords: (text: string) => void;
  onMeasure: (result: MeasureResult) => void;
  onStats?: (stats: ModelStats) => void;
  onLoadStart?: () => void;
  onLoadProgress?: (pct: number) => void;
  onLoadSuccess?: () => void;
  onLoadError?: (error: string) => void;
  onLoadPhase?: (phase: ModelLoadPhase, detail?: { progress?: number; message?: string }) => void;
}

const ACCENT = 0xf56a1d;
// Frames drawn and their average draw time, read by the viewer checks (window.__posEyeRender).
const renderStats = { frames: 0, avgMs: 0 };
function noteRender(ms: number) {
  renderStats.frames += 1;
  renderStats.avgMs = renderStats.avgMs ? renderStats.avgMs * 0.9 + ms * 0.1 : ms;
  (window as unknown as { __posEyeRender?: unknown }).__posEyeRender = renderStats;
}
// shortcut: points held on the GPU at once, about 24 bytes each; raise when the frame rate and memory measurements allow.
const CLOUD_POINT_BUDGET = 3_000_000;
const MAX_IN_FLIGHT = 4;

const ThreeViewer = forwardRef<ThreeViewerHandle, ThreeViewerProps>(function ThreeViewer(
  {
    modelUrl,
    reloadKey = 0,
    modelTransform = null,
    meshVisible,
    clip = null,
    cloudUrl = null,
    cloudStreamUrl = null,
    onCloudProgress,
    cloudVisible = false,
    selectMode = false,
    onSelection,
    measuring,
    wireframe = false,
    showOrtho = false,
    orthoUrl = null,
    modelReady = false,
    shift = null,
    unit = "metre",
    onPick,
    onCoords,
    onMeasure,
    onStats,
    onLoadStart,
    onLoadProgress,
    onLoadSuccess,
    onLoadError,
    onLoadPhase,
  },
  ref
) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const sceneRef = useRef<Scene | null>(null);
  const rootRef = useRef<Group | null>(null);
  const gridRef = useRef<GridHelper | null>(null);
  const cloudGroupRef = useRef<Group | null>(null);
  const measuresRef = useRef<Group | null>(null);
  const hoverMarkerRef = useRef<Mesh | null>(null);
  const markRef = useRef<Mesh | null>(null);
  const modelOffsetRef = useRef<Vector3>(new Vector3(0, 0, 0));
  const modelOriginRef = useRef<Vec3Tuple | null>(null);
  const isZUpToYUpRef = useRef<boolean>(false);
  const cameraRef = useRef<PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const rendererRef = useRef<WebGLRenderer | null>(null);
  const orthoGroupRef = useRef<Group | null>(null);
  const cachedMeshesRef = useRef<Mesh[]>([]);
  const requestRenderRef = useRef<() => void>(() => {});
  const dracoLoaderRef = useRef<DRACOLoader | null>(null);

  const measuringRef = useRef(measuring);
  measuringRef.current = measuring;

  const meshVisibleRef = useRef(meshVisible);
  meshVisibleRef.current = meshVisible;
  const clipRef = useRef(clip);
  clipRef.current = clip;
  const modelBaseYRef = useRef(0); // scene Y of the model's lowest point
  const cloudUpdate = useRef<(() => void) | null>(null); // recounts the streamed points when the height band changes

  // Mesh and points share the same height band; a material needs its planes set before it draws.
  // Picks skip what clipping hides: a click must not land on a surface the user cannot see.
  const visibleHits = <T extends { point: Vector3 }>(hits: T[]) => hits.filter((h) => inClipBand(clipRef.current, modelBaseYRef.current, h.point.y));
  const applyClip = (obj: Object3D) => {
    const planes = clipPlanes(clipRef.current, modelBaseYRef.current);
    obj.traverse((o) => {
      const mats = (o as Mesh).material;
      if (!mats) return;
      for (const m of Array.isArray(mats) ? mats : [mats]) m.clippingPlanes = planes;
    });
  };

  const cloudVisibleRef = useRef(cloudVisible);
  const selectModeRef = useRef(selectMode);
  selectModeRef.current = selectMode;
  const onSelectionRef = useRef(onSelection);
  onSelectionRef.current = onSelection;
  cloudVisibleRef.current = cloudVisible;

  const modelTransformRef = useRef<ModelTransform | null>(modelTransform);
  modelTransformRef.current = modelTransform;

  // Store callbacks in refs so inline parent handlers never recreate WebGL or re-fetch GLBs.
  const loadCallbacksRef = useRef({
    onStats,
    onLoadStart,
    onLoadProgress,
    onLoadPhase,
    onLoadSuccess,
    onLoadError,
  });
  loadCallbacksRef.current = {
    onStats,
    onLoadStart,
    onLoadProgress,
    onLoadPhase,
    onLoadSuccess,
    onLoadError,
  };

  const interactionCallbacksRef = useRef({ onCoords, onMeasure, onPick });
  interactionCallbacksRef.current = { onCoords, onMeasure, onPick };
  const placeRef = useRef({ shift, unit });
  placeRef.current = { shift, unit };

  // Multi-segment measurement: accumulate picks
  const picksRef = useRef<Vector3[]>([]);
  const totalDistRef = useRef(0);
  const loadIdRef = useRef<number>(0);
  const markerSizeRef = useRef(0.25);

  const disposeObjectTree = (obj: any) => {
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
  };

  const updateCachedMeshes = () => {
    const root = rootRef.current;
    if (!root) {
      cachedMeshesRef.current = [];
      return;
    }
    const meshes: Mesh[] = [];
    root.traverse((o) => {
      if (o instanceof Mesh && o.visible) {
        meshes.push(o);
      }
    });
    cachedMeshesRef.current = meshes;
    requestRenderRef.current();
  };

  const toWorldVector = (scenePt: Vector3): Vector3 => {
    const src = scenePointToSource(scenePt, modelOffsetRef.current, {
      origin: modelOriginRef.current,
      isZUpToYUp: isZUpToYUpRef.current,
    });
    return new Vector3(src.x, src.y, src.z);
  };

  const doResetCamera = () => {
    const root = rootRef.current;
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    if (!root || !camera || !controls) return;

    const box = new Box3().setFromObject(root);
    if (box.isEmpty()) {
      camera.position.set(40, 30, 40);
      controls.target.set(0, 0, 0);
      controls.update();
      requestRenderRef.current();
      return;
    }

    const center = box.getCenter(new Vector3());
    const size = box.getSize(new Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 5);

    // Grid cells stay round numbers (0.5, 5, 50 m...) and sit under the model.
    gridRef.current?.scale.setScalar(10 ** Math.ceil(Math.log10(maxDim / 200)));
    gridRef.current?.position.set(center.x, box.min.y, center.z);

    controls.target.copy(center);
    camera.position.copy(center).addScaledVector(FIT_DIRECTION, fitDistance(size, camera.fov, camera.aspect));
    camera.near = Math.max(0.01, maxDim / 1000);
    camera.far = Math.max(2000, maxDim * 50);
    camera.updateProjectionMatrix();
    controls.update();
    requestRenderRef.current();
  };

  const doClearMeasurements = () => {
    if (measuresRef.current) {
      disposeObjectTree(measuresRef.current);
      measuresRef.current.clear();
    }
    if (hoverMarkerRef.current) {
      hoverMarkerRef.current.visible = false;
    }
    picksRef.current = [];
    totalDistRef.current = 0;
    interactionCallbacksRef.current.onMeasure(null);
    requestRenderRef.current();
  };

  const mark = (at: Vector3 | null) => {
    if (!markRef.current) return;
    markRef.current.visible = at !== null;
    if (at) markRef.current.position.copy(at);
    markRef.current.scale.setScalar(markerSizeRef.current * 0.4);
    requestRenderRef.current();
  };

  const doShow = (target: ViewTarget): boolean => {
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    const { shift } = placeRef.current;
    if (!camera || !controls || !shift || !cachedMeshesRef.current.length) return false;
    const box = new Box3().setFromObject(rootRef.current!);
    const reach = box.getSize(new Vector3()).length();
    const hit = (from: Vector3, direction: Vector3) => visibleHits(new Raycaster(from, direction).intersectObjects(cachedMeshesRef.current, false))[0]?.point;
    // Use up what is left of a drag now, or it would push the view away from the place.
    controls.enableDamping = false;
    controls.update();
    controls.enableDamping = true;
    const source = { x: target.at[0] - shift[0], y: target.at[1] - shift[1], z: target.height ?? 0 };
    const { x, y, z } = sourceToScene(source, modelOffsetRef.current, modelOriginRef.current);
    const at = new Vector3(x, y, z);

    if (target.headingDeg != null && target.pitchDeg != null) {
      const { x: dx, y: dy, z: dz } = lookDirection(target.headingDeg, target.pitchDeg);
      const direction = new Vector3(dx, dy, dz);
      camera.position.copy(at);
      controls.target.copy(hit(at, direction) ?? at.clone().addScaledVector(direction, reach / 8));
    } else {
      if (target.height == null) {
        const ground = hit(new Vector3(x, box.max.y + 1, z), new Vector3(0, -1, 0));
        if (!ground) return false;
        at.copy(ground);
      }
      const back = camera.position.clone().sub(controls.target);
      controls.target.copy(at);
      camera.position.copy(at).add(back.setLength(Math.min(back.length(), reach / 6)));
    }
    controls.update();
    mark(at);
    return true;
  };

  useImperativeHandle(ref, () => ({
    modelCentre: () => {
      if (!isZUpToYUpRef.current || !cachedMeshesRef.current.length) return null;
      const centre = toWorldVector(new Vector3());
      return [centre.x, centre.y];
    },
    show: doShow,
    clearMark: () => mark(null),
    resetCamera: doResetCamera,
    getView: () => {
      const cam = cameraRef.current;
      const controls = controlsRef.current;
      if (!cam || !controls) return null;
      return { pos: cam.position.toArray() as Vec3, target: controls.target.toArray() as Vec3 };
    },
    setView: (view: { pos: Vec3; target: Vec3 }) => {
      const cam = cameraRef.current;
      const controls = controlsRef.current;
      if (!cam || !controls) return;
      // Drop any drag still coasting with damping, or the view drifts away from the saved one.
      controls.enableDamping = false;
      controls.update();
      controls.enableDamping = true;
      cam.position.set(...view.pos);
      controls.target.set(...view.target);
      controls.update();
      requestRenderRef.current();
    },
    clearMeasurements: doClearMeasurements,
    requestRender: () => requestRenderRef.current(),
    takeScreenshot: () => {
      const renderer = rendererRef.current;
      const scene = sceneRef.current;
      const camera = cameraRef.current;
      const canvas = canvasRef.current;
      if (!renderer || !scene || !camera || !canvas) return null;
      // Force an immediate render into framebuffer right before capture
      renderer.render(scene, camera);
      try {
        return canvas.toDataURL("image/png");
      } catch {
        return null;
      }
    },
  }));

  // Setup WebGL Scene and Demand-Driven Render Loop
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer({
        canvas,
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
        preserveDrawingBuffer: true,
      });
      renderer.localClippingEnabled = true;
    } catch (e: any) {
      const msg = `3D graphics are not available on this computer. Update the graphics driver, then restart posEye. (${e?.message || "WebGL unavailable"})`;
      loadCallbacksRef.current.onLoadPhase?.("failed", { message: msg });
      loadCallbacksRef.current.onLoadError?.(msg);
      return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    rendererRef.current = renderer;

    const scene = new Scene();
    sceneRef.current = scene;

    const camera = new PerspectiveCamera(50, 1, 0.1, 100000);
    camera.position.set(40, 30, 40);
    cameraRef.current = camera;

    const controls = new OrbitControls(camera, canvas);
    controls.enableDamping = true;
    controls.dampingFactor = 0.05;
    controls.screenSpacePanning = true;
    controlsRef.current = controls;

    // Lighting
    const mainLight = new DirectionalLight(0xffffff, 1.3);
    mainLight.position.set(80, 120, 50);
    scene.add(mainLight);

    const fillLight = new DirectionalLight(0x90caf9, 0.7);
    fillLight.position.set(-80, -40, -50);
    scene.add(fillLight);

    scene.add(new AmbientLight(0xffffff, 0.65));

    // Ground reference grid
    const grid = new GridHelper(200, 40, 0x7d8896, 0x7d8896);
    gridRef.current = grid;
    grid.material.transparent = true;
    grid.material.opacity = 0.3; // visible on both the light and the dark viewport
    scene.add(grid);

    // Groups
    const root = new Group();
    const cloudGroup = new Group();
    const measures = new Group();
    const orthoGroup = new Group();
    rootRef.current = root;
    cloudGroupRef.current = cloudGroup;
    measuresRef.current = measures;
    orthoGroupRef.current = orthoGroup;
    scene.add(root, cloudGroup, measures, orthoGroup);

    // Hover marker for measuring
    const hoverMarker = new Mesh(
      new RingGeometry(0.08, 0.22, 24),
      new MeshBasicMaterial({ color: ACCENT, side: DoubleSide, transparent: true, opacity: 0.85 })
    );
    hoverMarker.visible = false;
    scene.add(hoverMarker);
    hoverMarkerRef.current = hoverMarker;

    // Drawn over the terrain. Invisible from inside, so it does not cover the view from a frame's camera.
    const markMesh = new Mesh(new SphereGeometry(1, 20, 20), new MeshBasicMaterial({ color: ACCENT, depthTest: false }));
    markMesh.visible = false;
    markMesh.renderOrder = 1; // after the model, which is added later
    scene.add(markMesh);
    markRef.current = markMesh;

    const raycaster = new Raycaster();
    const pointer = new Vector2();

    // Demand-Driven Render Loop
    let renderRequested = false;
    const render = () => {
      renderRequested = false;
      if (!rendererRef.current || !cameraRef.current || !sceneRef.current) return;
      const animating = controls.update();
      const t0 = performance.now();
      rendererRef.current.render(sceneRef.current, cameraRef.current);
      noteRender(performance.now() - t0);
      if (animating) {
        requestRender();
      }
    };

    const requestRender = () => {
      if (!renderRequested) {
        renderRequested = true;
        requestAnimationFrame(render);
      }
    };
    requestRenderRef.current = requestRender;

    controls.addEventListener("change", requestRender);

    const resize = () => {
      if (!canvas) return;
      const w = canvas.clientWidth || canvas.parentElement?.clientWidth || 800;
      const h = canvas.clientHeight || canvas.parentElement?.clientHeight || 600;
      renderer.setSize(w, h, false);
      camera.aspect = w / Math.max(h, 1);
      camera.updateProjectionMatrix();
      requestRender();
    };
    resize();

    const ro = new ResizeObserver(resize);
    if (canvas.parentElement) ro.observe(canvas.parentElement);

    // Throttled Pointer Movement for Picking
    let pointerRafId: number | null = null;
    const onPointerMove = (ev: PointerEvent) => {
      if (pointerRafId !== null) return;
      pointerRafId = requestAnimationFrame(() => {
        pointerRafId = null;
        if (!canvas || !cameraRef.current) return;
        const rect = canvas.getBoundingClientRect();
        pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
        pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;

        raycaster.setFromCamera(pointer, cameraRef.current);
        const meshes = meshVisibleRef.current ? cachedMeshesRef.current : [];
        if (meshes.length === 0) {
          interactionCallbacksRef.current.onCoords("—");
          if (hoverMarkerRef.current?.visible) {
            hoverMarkerRef.current.visible = false;
            requestRender();
          }
          return;
        }

        // Non-recursive test against flat cached mesh array for high-FPS picking
        const hits = visibleHits(raycaster.intersectObjects(meshes, false));
        if (hits.length === 0) {
          interactionCallbacksRef.current.onCoords("—");
          if (hoverMarkerRef.current?.visible) {
            hoverMarkerRef.current.visible = false;
            requestRender();
          }
          return;
        }

        const hit = hits[0];
        const p = hit.point;
        const worldP = toWorldVector(p);

        const { shift, unit } = placeRef.current;
        const label = shift
          ? `${formatPosition([worldP.x + shift[0], worldP.y + shift[1]], unit)}, H\u00a0${worldP.z.toFixed(2)}`
          : isZUpToYUpRef.current || modelOriginRef.current
            ? `E: ${worldP.x.toFixed(2)}  N: ${worldP.y.toFixed(2)}  H: ${worldP.z.toFixed(2)}`
            : `X: ${worldP.x.toFixed(2)}  Y: ${worldP.y.toFixed(2)}  Z: ${worldP.z.toFixed(2)}`;
        interactionCallbacksRef.current.onCoords(label);

        if (measuringRef.current && hoverMarkerRef.current) {
          hoverMarkerRef.current.position.copy(p);
          if (hit.face) {
            hoverMarkerRef.current.quaternion.setFromUnitVectors(new Vector3(0, 0, 1), hit.face.normal);
          }
          hoverMarkerRef.current.scale.setScalar(markerSizeRef.current * 5);
          hoverMarkerRef.current.visible = true;
          requestRender();
        } else if (hoverMarkerRef.current?.visible) {
          hoverMarkerRef.current.visible = false;
          requestRender();
        }
      });
    };

    // Orbiting works while measuring, so only a press and release in place adds a point.
    let press: { x: number; y: number } | null = null;
    const onPointerDown = (ev: PointerEvent) => {
      press = ev.button === 0 ? { x: ev.clientX, y: ev.clientY } : null;
    };
    const onPointerUp = (ev: PointerEvent) => {
      const start = press;
      press = null;
      if (!start || !measuringRef.current || Math.hypot(ev.clientX - start.x, ev.clientY - start.y) > 4) return;

      const rect = canvas.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;

      raycaster.setFromCamera(pointer, camera);
      const meshes = meshVisibleRef.current ? cachedMeshesRef.current : [];
      const hits = visibleHits(raycaster.intersectObjects(meshes, false));
      if (hits.length === 0) return;

      const hit = hits[0];
      const pt = hit.point.clone();
      const picks = picksRef.current;

      const markerGeom = new SphereGeometry(markerSizeRef.current, 16, 16);
      // Drawn over the terrain: a straight measurement line would otherwise disappear into it.
      const markerMat = new MeshBasicMaterial({ color: ACCENT, depthTest: false });
      const marker = new Mesh(markerGeom, markerMat);
      marker.position.copy(pt);
      measures.add(marker);

      if (picks.length > 0) {
        const prev = picks[picks.length - 1];
        const lineGeom = new BufferGeometry().setFromPoints([prev, pt]);
        const lineMat = new LineBasicMaterial({ color: ACCENT, depthTest: false });
        measures.add(new Line(lineGeom, lineMat));

        const segDist = prev.distanceTo(pt);
        totalDistRef.current += segDist;

        interactionCallbacksRef.current.onMeasure({
          distance: totalDistRef.current,
          a: picks[0].clone(),
          b: pt.clone(),
          worldA: toWorldVector(picks[0]),
          worldB: toWorldVector(pt),
        });
      } else {
        const worldPt = toWorldVector(pt);
        interactionCallbacksRef.current.onMeasure({
          distance: 0,
          a: pt.clone(),
          b: pt.clone(),
          worldA: worldPt.clone(),
          worldB: worldPt.clone(),
        });
      }

      picks.push(pt);
      requestRender();
    };

    const onDoubleClick = (ev: MouseEvent) => {
      const { shift } = placeRef.current;
      if (!shift || measuringRef.current || !meshVisibleRef.current) return;
      const rect = canvas.getBoundingClientRect();
      pointer.set(((ev.clientX - rect.left) / rect.width) * 2 - 1, 1 - ((ev.clientY - rect.top) / rect.height) * 2);
      raycaster.setFromCamera(pointer, camera);
      const hit = visibleHits(raycaster.intersectObjects(cachedMeshesRef.current, false))[0];
      if (!hit) return;
      const at = toWorldVector(hit.point);
      interactionCallbacksRef.current.onPick?.([at.x + shift[0], at.y + shift[1]], at.z);
    };

    canvas.addEventListener("dblclick", onDoubleClick);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointerup", onPointerUp);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return; // Ctrl+R is not "fit model"
      if (e.key === "r" || e.key === "R") {
        doResetCamera();
      } else if (e.key === "Escape") {
        doClearMeasurements();
      }
    };
    window.addEventListener("keydown", onKeyDown);

    // WebGL Context Loss Handling
    const onContextLost = (e: Event) => {
      e.preventDefault();
      loadCallbacksRef.current.onLoadError?.("The graphics driver was reset. The view returns as soon as Windows restores it.");
    };
    const onContextRestored = () => {
      loadCallbacksRef.current.onLoadPhase?.(cachedMeshesRef.current.length ? "loaded" : "idle");
      requestRender();
    };
    canvas.addEventListener("webglcontextlost", onContextLost);
    canvas.addEventListener("webglcontextrestored", onContextRestored);

    // Initial render
    requestRender();

    return () => {
      canvas.removeEventListener("dblclick", onDoubleClick);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("webglcontextlost", onContextLost);
      canvas.removeEventListener("webglcontextrestored", onContextRestored);
      window.removeEventListener("keydown", onKeyDown);
      ro.disconnect();
      if (pointerRafId !== null) cancelAnimationFrame(pointerRafId);
      controls.removeEventListener("change", requestRender);
      disposeObjectTree(root);
      disposeObjectTree(cloudGroup);
      disposeObjectTree(measures);
      disposeObjectTree(orthoGroup);
      disposeObjectTree(hoverMarker);
      disposeObjectTree(markMesh);
      controls.dispose();
      controlsRef.current = null;
      renderer.dispose();
      renderer.forceContextLoss(); // free the WebGL context now; browsers allow only a few per page
      rendererRef.current = null;
      sceneRef.current = null;
      cameraRef.current = null;
    };
  }, []);

  // Update cursor style when measuring mode changes
  useEffect(() => {
    const canvas = canvasRef.current;
    if (canvas) {
      canvas.style.cursor = measuring ? "crosshair" : "grab";
    }
    if (!measuring && hoverMarkerRef.current) {
      hoverMarkerRef.current.visible = false;
      requestRenderRef.current();
    }
  }, [measuring]);

  // Update mesh layer visibility
  useEffect(() => {
    if (rootRef.current) {
      rootRef.current.visible = meshVisible;
    }
    updateCachedMeshes();
  }, [meshVisible]);

  // Update point cloud layer visibility
  useEffect(() => {
    if (cloudGroupRef.current) {
      cloudGroupRef.current.visible = cloudVisible;
    }
    requestRenderRef.current();
  }, [cloudVisible]);

  // Toggle wireframe on all meshes
  useEffect(() => {
    if (!rootRef.current) return;
    rootRef.current.traverse((o) => {
      if (o instanceof Mesh) {
        if (Array.isArray(o.material)) {
          o.material.forEach((m: any) => {
            if ("wireframe" in m) m.wireframe = wireframe;
          });
        } else if ("wireframe" in o.material) {
          (o.material as any).wireframe = wireframe;
        }
      }
    });
    requestRenderRef.current();
  }, [wireframe]);

  // Orthophoto overlay plane
  useEffect(() => {
    const group = orthoGroupRef.current;
    if (!group) return;
    group.visible = showOrtho;
    disposeObjectTree(group);
    group.clear();
    if (!showOrtho || !orthoUrl || !modelReady) {
      requestRenderRef.current();
      return;
    }
    const loader = new TextureLoader();
    const token = apiTokenSync();
    if (token) loader.setRequestHeader({ Authorization: `Bearer ${token}` });
    let disposed = false;
    loader.load(
      orthoUrl,
      (texture: Texture) => {
        if (disposed) {
          texture.dispose();
          return;
        }
        const root = rootRef.current;
        const box = root ? new Box3().setFromObject(root) : new Box3();
        const size = box.isEmpty() ? new Vector3(20, 1, 20) : box.getSize(new Vector3());
        const plane = new Mesh(
          new PlaneGeometry(Math.max(size.x, 1), Math.max(size.z, 1)),
          new MeshBasicMaterial({ map: texture, side: DoubleSide, transparent: true, opacity: 0.9 })
        );
        plane.rotation.x = -Math.PI / 2;
        plane.position.y = box.isEmpty() ? -0.05 : box.min.y - 0.05;
        group.add(plane);
        requestRenderRef.current();
      },
      undefined,
      () => {
        if (!disposed) toast("Could not load the orthophoto layer.", "err");
      }
    );
    return () => {
      disposed = true;
    };
  }, [showOrtho, orthoUrl, modelReady]);

  // Streamed point cloud: the octree nodes the camera needs, loaded as they come into view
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

  // Height band: clip the mesh and the points together
  useEffect(() => {
    if (rootRef.current) applyClip(rootRef.current);
    if (cloudGroupRef.current) applyClip(cloudGroupRef.current);
    cloudUpdate.current?.();
    requestRenderRef.current();
  }, [clip, modelReady, reloadKey]);

  // Selecting takes the drag, so the camera does not orbit while the mode is on
  useEffect(() => {
    if (controlsRef.current) controlsRef.current.enabled = !selectMode;
  }, [selectMode, modelReady]);

  // Point selection: a box dragged on screen picks the visible (not clipped) points inside it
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

  // Debug hook for checks: scene-space bounds of the mesh and the points layer, as [min, max]
  useEffect(() => {
    const boundsOf = (o: Object3D | null) => {
      if (!o || o.children.length === 0) return null;
      const b = new Box3().setFromObject(o);
      return [b.min.toArray(), b.max.toArray()];
    };
    (window as unknown as { __posEyeBounds?: unknown }).__posEyeBounds = () => ({
      mesh: boundsOf(rootRef.current),
      cloud: boundsOf(cloudGroupRef.current),
    });
  }, []);

  // Point Cloud Preview Overlay (cloud.json)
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

  // Model Loading with DRACOLoader and Multi-Phase Progress
  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;

    const currentLoadId = ++loadIdRef.current;
    disposeObjectTree(root);
    root.clear();
    cachedMeshesRef.current = [];
    if (measuresRef.current) {
      disposeObjectTree(measuresRef.current);
      measuresRef.current.clear();
    }
    if (markRef.current) markRef.current.visible = false;
    picksRef.current = [];
    totalDistRef.current = 0;
    modelOffsetRef.current.set(0, 0, 0);
    modelOriginRef.current = null;
    isZUpToYUpRef.current = false;
    loadCallbacksRef.current.onStats?.({ vertices: 0, triangles: 0 });
    requestRenderRef.current();

    if (!modelUrl) {
      loadCallbacksRef.current.onLoadPhase?.("idle");
      return;
    }

    loadCallbacksRef.current.onLoadStart?.();
    loadCallbacksRef.current.onLoadPhase?.("initializing");

    // 45-second stall timeout guard: resets while XHR download progresses
    const loadTimeoutMs = 45_000;
    let loadTimer: ReturnType<typeof setTimeout> | null = null;
    let lastLoaded = 0;

    const clearLoadTimer = () => {
      if (loadTimer !== null) {
        clearTimeout(loadTimer);
        loadTimer = null;
      }
    };

    const resetLoadTimer = () => {
      clearLoadTimer();
      loadTimer = setTimeout(() => {
        if (currentLoadId !== loadIdRef.current) return;
        const err = "Model load timed out after 45 seconds. The file may be too large, the decoder stalled, or the API is unreachable.";
        loadCallbacksRef.current.onLoadPhase?.("failed", { message: err });
        loadCallbacksRef.current.onLoadError?.(err);
      }, loadTimeoutMs);
    };

    resetLoadTimer();

    // Initialize GLTFLoader and local offline DRACOLoader
    const loader = new GLTFLoader();
    const dracoLoader = new DRACOLoader();
    // Use resolver: avoids relative-path breakage under nested routes like /viewer/job-123
    dracoLoader.setDecoderPath(resolveDracoDecoderPath());
    dracoLoaderRef.current = dracoLoader;
    loader.setDRACOLoader(dracoLoader);

    const token = apiTokenSync();
    if (token) {
      loader.setRequestHeader({ Authorization: `Bearer ${token}` });
    }

    loadCallbacksRef.current.onLoadPhase?.("fetching", { progress: 0 });

    loader.load(
      modelUrl,
      (gltf) => {
        if (currentLoadId !== loadIdRef.current) {
          disposeObjectTree(gltf.scene);
          dracoLoader.dispose();
          return;
        }

        clearLoadTimer();
        loadCallbacksRef.current.onLoadPhase?.("parsing");

        let totalVerts = 0;
        let totalTriangles = 0;

        gltf.scene.traverse((obj) => {
          if (obj instanceof Mesh) {
            if (obj.material) {
              if (Array.isArray(obj.material)) {
                obj.material.forEach((m) => {
                  m.side = DoubleSide;
                });
              } else if (obj.material.map) {
                // Photo textures already contain the daylight; lighting them again hides the real colours.
                const lit = obj.material;
                obj.material = new MeshBasicMaterial({ map: lit.map, side: DoubleSide });
                lit.dispose();
              } else if ("side" in obj.material) {
                obj.material.side = DoubleSide;
              }
            }
            if (obj.geometry) {
              const count = obj.geometry.attributes?.position?.count ?? 0;
              totalVerts += count;
              if (obj.geometry.index) {
                totalTriangles += obj.geometry.index.count / 3;
              } else {
                totalTriangles += count / 3;
              }
            }
          }
        });

        if (totalVerts === 0 || totalTriangles === 0) {
          disposeObjectTree(gltf.scene);
          dracoLoader.dispose();
          loadCallbacksRef.current.onStats?.({ vertices: 0, triangles: 0 });
          const err = "Model contains no usable polygon geometry.";
          loadCallbacksRef.current.onLoadPhase?.("failed", { message: err });
          loadCallbacksRef.current.onLoadError?.(err);
          return;
        }

        loadCallbacksRef.current.onLoadPhase?.("uploading");

        const cesiumCenter = extractCesiumRtcCenter(gltf);
        const transform = modelTransformRef.current;
        const applyZUp = shouldApplyZUpToYUp(transform, cesiumCenter !== null);
        if (applyZUp) {
          gltf.scene.rotation.x = -Math.PI / 2;
          gltf.scene.updateMatrixWorld(true);
        }

        isZUpToYUpRef.current = applyZUp || transform?.axisConvention === "z_up_to_y_up";
        modelOriginRef.current = cesiumCenter ?? transform?.origin ?? null;

        const origBox = new Box3().setFromObject(gltf.scene);
        const center = origBox.getCenter(new Vector3());
        const size = origBox.getSize(new Vector3());
        markerSizeRef.current = Math.max(size.x, size.y, size.z) / 160;

        gltf.scene.position.sub(center);
        modelOffsetRef.current.copy(center);
        modelBaseYRef.current = origBox.min.y - center.y;

        root.add(gltf.scene);
        applyClip(gltf.scene);
        root.visible = meshVisibleRef.current;
        updateCachedMeshes();

        loadCallbacksRef.current.onStats?.({
          vertices: Math.round(totalVerts),
          triangles: Math.round(totalTriangles),
          bbox: {
            min: { x: origBox.min.x, y: origBox.min.y, z: origBox.min.z },
            max: { x: origBox.max.x, y: origBox.max.y, z: origBox.max.z },
            size: { x: size.x, y: size.y, z: size.z },
          },
        });

        loadCallbacksRef.current.onLoadPhase?.("framing");
        // Frame camera to actual model bounds BEFORE initial render
        doResetCamera();
        // Defer shader compilation and rendering to next frame so UI can paint framing state
        requestAnimationFrame(() => {
          if (currentLoadId !== loadIdRef.current) return;
          loadCallbacksRef.current.onLoadPhase?.("rendering");
          if (rendererRef.current && sceneRef.current && cameraRef.current) {
            try {
              rendererRef.current.compile(sceneRef.current, cameraRef.current);
              rendererRef.current.render(sceneRef.current, cameraRef.current);
              loadCallbacksRef.current.onLoadPhase?.("loaded");
              loadCallbacksRef.current.onLoadSuccess?.();
            } catch (renderErr: any) {
              const errMsg = renderErr?.message || "Shader compilation or WebGL render failed.";
              loadCallbacksRef.current.onLoadPhase?.("failed", { message: errMsg });
              loadCallbacksRef.current.onLoadError?.(errMsg);
            }
          } else {
            loadCallbacksRef.current.onLoadPhase?.("loaded");
            loadCallbacksRef.current.onLoadSuccess?.();
          }
        });
      },
      (xhr) => {
        if (currentLoadId !== loadIdRef.current) return;
        if (xhr.loaded > lastLoaded) {
          lastLoaded = xhr.loaded;
          resetLoadTimer();
        }
        if (xhr.total && xhr.total > 0) {
          const pct = Math.round((xhr.loaded / xhr.total) * 100);
          loadCallbacksRef.current.onLoadProgress?.(pct);
          loadCallbacksRef.current.onLoadPhase?.("fetching", { progress: pct });
        }
      },
      (err: any) => {
        if (currentLoadId !== loadIdRef.current) return;
        let errorMsg = "Failed to load 3D GLB model.";
        if (err instanceof Error) {
          errorMsg = err.message;
        } else if (err?.target?.status) {
          errorMsg = `HTTP ${err.target.status}: ${err.target.statusText || "Unable to retrieve model asset"}`;
        } else if (typeof err === "string") {
          errorMsg = err;
        }
        if (err?.target?.status === 401 || String(errorMsg).includes("401")) {
          errorMsg = "Authentication failed (401 Unauthorized) retrieving model asset.";
        }
        clearLoadTimer();
        loadCallbacksRef.current.onLoadPhase?.("failed", { message: errorMsg });
        loadCallbacksRef.current.onLoadError?.(errorMsg);
      }
    );

    return () => {
      loadIdRef.current += 1;
      clearLoadTimer();
      dracoLoader.dispose();
    };
  }, [modelUrl, reloadKey]);

  return (
    <canvas
      ref={canvasRef}
      style={{
        width: "100%",
        height: "100%",
        display: "block",
        outline: "none",
      }}
    />
  );
});

export default ThreeViewer;
