// The home page's single subject: Manorbier Castle (third-party CC BY 4.0 photogrammetry, see website/README.md),
// driven by one normalized progress value p in 0..1. Also used by tools/render-poster.html so posters and stills
// are rendered from exactly the same poses.
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';

export const CASTLE_URL = `${import.meta.env.BASE_URL}models/showcase-castle.glb`;
const DRACO_PATH = `${import.meta.env.BASE_URL}draco/`;

const ACCENT = new THREE.Color('#de6e42');
const BONE = new THREE.Color('#efe8da');

// World units after normalisation: the castle's long side spans 100, ground sits near y = 0.
// Camera keyframes: progress, camera position, look-at target. One Catmull-Rom path through each.
export const KEYS = [
  { p: 0.0, pos: [-118, 13, -132], look: [-4, -14, -6] }, // 1 Silhouette: near ground level from the north-west, towers against the dark
  { p: 0.12, pos: [-110, 14, -124], look: [-4, -14, -6] }, //   slow push while the headline reads
  { p: 0.3, pos: [-28, 66, -150], look: [15, 6, -8] }, // 2 Capture: rising arc along the north front
  { p: 0.55, pos: [62, 128, -116], look: [-15, 5, -5] }, // 3 Reconstruct: high over the curtain wall, the scan plane sweeps down
  { p: 0.74, pos: [6, 30, -58], look: [-22, 14, -16] }, // 4 Descent: dive past the round tower's shoulder
  { p: 0.9, pos: [-20, 30, -70], look: [-24, 13, -16] }, // 5 Inspect: three-quarter on the round tower and gatehouse
  { p: 1.0, pos: [-25, 29, -67], look: [-24, 13, -16] }, // 6 Handoff: a last few metres of drift
];

const smooth = (t) => t * t * (3 - 2 * t);
export const ramp = (p, a, b) => smooth(THREE.MathUtils.clamp((p - a) / (b - a), 0, 1));

// Scan plane height as a fraction of the model's height: 1 = above everything (all points), 0 = below (all stone).
export const scanAt = (p) => 1 - ramp(p, 0.33, 0.6);
export const pointsAt = (p) => 1 - ramp(p, 0.6, 0.7);

function buildPath() {
  const pos = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k.pos)), false, 'centripetal');
  const look = new THREE.CatmullRomCurve3(KEYS.map((k) => new THREE.Vector3(...k.look)), false, 'centripetal');
  // Map progress to curve parameter so each key lands at its own p (curve points are evenly spaced in t).
  const n = KEYS.length - 1;
  const toT = (p) => {
    let i = 0;
    while (i < n - 1 && p > KEYS[i + 1].p) i += 1;
    const a = KEYS[i].p;
    const b = KEYS[i + 1].p;
    const local = b > a ? smooth(THREE.MathUtils.clamp((p - a) / (b - a), 0, 1)) : 0;
    return (i + local) / n;
  };
  return { pos, look, toT };
}

function stoneMaterial(src, uniforms) {
  // Lit stone: the GLB ships without normals, so they are computed at load (see createCastleScene).
  const mat = new THREE.MeshStandardMaterial({ map: src.map || null, color: 0xffffff, roughness: 0.92, metalness: 0, side: THREE.DoubleSide });
  mat.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWorld;')
      .replace('#include <project_vertex>', '#include <project_vertex>\nvWorld = (modelMatrix * vec4(transformed, 1.0)).xyz;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vWorld;\nuniform float uScan;\nuniform vec3 uAccent;\nuniform float uGrade;')
      .replace(
        '#include <dithering_fragment>',
        [
          '#include <dithering_fragment>',
          'if (vWorld.y < uScan) discard;', // stone exists only where the plane has already passed
          'float edge = 1.0 - smoothstep(0.0, 1.0, vWorld.y - uScan);',
          'vec3 c = gl_FragColor.rgb;',
          'float l = dot(c, vec3(0.299, 0.587, 0.114));',
          'c = mix(vec3(l), c, 0.72) * vec3(1.03, 1.0, 0.96);', // restrained grade so stone reads warmer than grass
          'c = mix(c, uAccent * 1.2, edge * 0.75);',
          'gl_FragColor.rgb = c;',
        ].join('\n'),
      );
  };
  return mat;
}

function pointsMaterial(uniforms, pixelRatio) {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: { ...uniforms, uOpacity: { value: 1 }, uSize: { value: 1.6 * pixelRatio }, uBone: { value: BONE } },
    vertexShader: `
      uniform float uScan; uniform float uSize;
      varying float vNear; varying float vAbove;
      void main() {
        vec4 w = modelMatrix * vec4(position, 1.0);
        vAbove = step(uScan, w.y);
        vNear = 1.0 - smoothstep(0.0, 2.5, uScan - w.y);
        vec4 mv = viewMatrix * w;
        gl_Position = projectionMatrix * mv;
        gl_PointSize = uSize * (1.0 + vNear * 1.4) * (220.0 / -mv.z);
      }`,
    fragmentShader: `
      uniform vec3 uAccent; uniform vec3 uBone; uniform float uOpacity;
      varying float vNear; varying float vAbove;
      void main() {
        if (vAbove > 0.5) discard; // above the plane the stone has taken over
        vec2 d = gl_PointCoord - 0.5;
        if (dot(d, d) > 0.25) discard;
        vec3 c = mix(uBone, uAccent, vNear);
        gl_FragColor = vec4(c, uOpacity * (0.55 + vNear * 0.45));
      }`,
  });
}

export async function createCastleScene(canvas, { maxPixelRatio = 1.5, viewShiftX = 0 } = {}) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: 'high-performance' });
  const pixelRatio = Math.min(window.devicePixelRatio || 1, maxPixelRatio);
  renderer.setPixelRatio(pixelRatio);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.setClearColor(0x111213, 1);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.22;

  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0x111213, 260, 520);
  // Light: a cool sky fill, a low warm key raking in from the west, and no shadows (the stone is lit by form alone).
  scene.add(new THREE.HemisphereLight(0xcfd9e6, 0x3a3226, 1.6));
  const key = new THREE.DirectionalLight(0xffd6a8, 2.6);
  key.position.set(-140, 70, 30);
  scene.add(key);
  // Cool fill from the opposite side, so shaded walls and grass keep their colour instead of going black.
  const fill = new THREE.DirectionalLight(0xbfd0e8, 0.9);
  fill.position.set(120, 50, -40);
  scene.add(fill);
  const camera = new THREE.PerspectiveCamera(32, 1, 1, 2000);

  const draco = new DRACOLoader();
  draco.setDecoderPath(DRACO_PATH);
  const loader = new GLTFLoader();
  loader.setDRACOLoader(draco);
  let gltf;
  try {
    gltf = await loader.loadAsync(CASTLE_URL);
  } finally {
    draco.dispose(); // terminate decoder workers once the single asset is decoded (or failed)
  }

  // Normalise: centre on x/z, ground at y = 0, long side = 100 units.
  const model = gltf.scene;
  const raw = new THREE.Box3().setFromObject(model);
  const size = raw.getSize(new THREE.Vector3());
  const scale = 100 / Math.max(size.x, size.z);
  const centre = raw.getCenter(new THREE.Vector3());
  const rig = new THREE.Group();
  model.position.set(-centre.x, -raw.min.y, -centre.z);
  rig.add(model);
  rig.scale.setScalar(scale);
  scene.add(rig);
  rig.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(rig);

  const uniforms = { uScan: { value: 1e4 }, uAccent: { value: ACCENT } };
  const positions = [];
  const v = new THREE.Vector3();
  model.traverse((obj) => {
    if (!obj.isMesh) return;
    if (!obj.geometry.attributes.normal) obj.geometry.computeVertexNormals();
    const old = obj.material;
    obj.material = stoneMaterial(old, uniforms);
    old.dispose();
    const pos = obj.geometry.attributes.position;
    for (let i = 0; i < pos.count; i += 2) {
      v.fromBufferAttribute(pos, i).applyMatrix4(obj.matrixWorld);
      positions.push(v.x, v.y, v.z);
    }
  });

  // "Sampled mesh vertices": the GLB's own vertices drawn as points, nothing invented.
  const pointsGeo = new THREE.BufferGeometry();
  pointsGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  const pMat = pointsMaterial(uniforms, pixelRatio);
  const points = new THREE.Points(pointsGeo, pMat);
  points.frustumCulled = false;
  scene.add(points);

  // The scan plane itself: a thin accent outline of the site footprint that rides down with uScan.
  const pad = 6;
  const outline = new THREE.LineLoop(
    new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(box.min.x - pad, 0, box.min.z - pad),
      new THREE.Vector3(box.max.x + pad, 0, box.min.z - pad),
      new THREE.Vector3(box.max.x + pad, 0, box.max.z + pad),
      new THREE.Vector3(box.min.x - pad, 0, box.max.z + pad),
    ]),
    new THREE.LineBasicMaterial({ color: ACCENT, transparent: true, opacity: 0 }),
  );
  scene.add(outline);

  const path = buildPath();
  const look = new THREE.Vector3();
  const parallax = new THREE.Vector2();
  const yTop = box.max.y + 1;
  const yBottom = box.min.y - 1;

  // Keep the horizontal field of view of a 3:2 frame on taller screens, so the castle is never cropped.
  const BASE_FOV = 32;
  const fitFov = (a) => (a >= 1.5 ? BASE_FOV : THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(BASE_FOV / 2)) * (1.5 / a))));

  let width = 1;
  let height = 1;
  function setSize(w, h) {
    width = Math.max(1, Math.round(w));
    height = Math.max(1, Math.round(h));
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.fov = fitFov(camera.aspect);
    if (viewShiftX) camera.setViewOffset(width, height, -viewShiftX * width, 0, width, height);
    else camera.clearViewOffset();
    camera.updateProjectionMatrix();
  }

  function apply(p) {
    const t = path.toT(p);
    path.pos.getPoint(t, camera.position);
    path.look.getPoint(t, look);
    // A few degrees of pointer parallax, only once the camera has settled on the close view.
    const settle = ramp(p, 0.86, 0.94);
    if (settle > 0) {
      camera.position.x += parallax.x * 6 * settle;
      camera.position.y += parallax.y * 3 * settle;
    }
    camera.lookAt(look);

    const s = scanAt(p);
    const y = yBottom + (yTop - yBottom) * s;
    uniforms.uScan.value = s >= 1 ? 1e4 : s <= 0 ? -1e4 : y;
    pMat.uniforms.uOpacity.value = pointsAt(p);
    points.visible = pMat.uniforms.uOpacity.value > 0.01;
    outline.position.y = y;
    outline.material.opacity = s > 0 && s < 1 ? 0.9 : 0;
    outline.visible = outline.material.opacity > 0;
  }

  function render(p) {
    apply(p);
    renderer.render(scene, camera);
  }

  function setParallax(x, y) {
    parallax.set(x, y);
  }

  async function warm() {
    // Compile every program once (stone, points, outline) so the first sweep does not hitch.
    apply(0.45);
    if (renderer.compileAsync) await renderer.compileAsync(scene, camera);
  }

  function dispose() {
    scene.traverse((obj) => {
      obj.geometry?.dispose?.();
      const mats = Array.isArray(obj.material) ? obj.material : obj.material ? [obj.material] : [];
      mats.forEach((m) => {
        m.map?.dispose?.();
        m.dispose?.();
      });
    });
    renderer.dispose();
  }

  function setAspect(a) {
    camera.aspect = a;
    camera.fov = fitFov(a);
    camera.updateProjectionMatrix();
  }

  return { renderer, scene, camera, setSize, setAspect, render, setParallax, warm, dispose, box };
}
