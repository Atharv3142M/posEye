import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { initChrome } from '../lib/chrome.js';
import {
  addStudioLighting,
  buildVertexPointCloud,
  clearStageFallback,
  createRenderer,
  hasWebGL,
  loadGLB,
  normalizeModel,
  showStageFallback,
} from '../lib/models.js';

initChrome();

const MODELS = {
  stage: {
    file: 'stage-field.glb',
    title: 'Festival field, reconstructed by posEye',
    source: 'Made by posEye 1.1.0b1 (development version, medium preset) from 86 frames of JB3D drone footage, CC BY 4.0. All 211,870 triangles, textures at full size; Draco and WebP compression for the web.',
    camera: [-0.45, 0.72, -1.15],
    target: [0.05, 0.2, 0.05],
    // The drone footage already contains the daylight, so the texture is shown as filmed instead of lit again.
    unlit: true,
    points: 170000,
    pointSize: 0.012,
  },
  castle: {
    file: 'showcase-castle.glb',
    title: 'Manorbier Castle (third-party photogrammetry demo)',
    source: '"manorbier castle" by jaymie.james, CC BY 4.0, from Sketchfab. Drone photogrammetry made with other software, not posEye. Reduced for the web (simplified, WebP texture, Draco).',
    // Same framing as the home page's closing shot (home units x 0.052, the lab's 5.2-unit normalisation).
    camera: [-1.3, 1.51, -3.48],
    target: [-1.25, 0.68, -0.83],
  },
  cliff: {
    file: 'coastal-cliff.glb',
    title: 'Coastal Cliff 01 (CC0)',
    source: 'Poly Haven photogrammetry scan, CC0. Not made with posEye; included for comparison.',
    camera: [4.9, 2.5, 5.2],
  },
};

const requested = new URLSearchParams(window.location.search).get('model');
const initialKey = Object.hasOwn(MODELS, requested || '') ? requested : 'stage';

function setLoader(pct, done = false) {
  const el = document.querySelector('#viewer-loader');
  if (!el) return;
  el.classList.toggle('done', done);
  const bar = el.querySelector('.stage-bar i');
  const txt = el.querySelector('.loader-text');
  if (bar && Number.isFinite(pct)) bar.style.width = `${pct}%`;
  if (txt && Number.isFinite(pct)) txt.textContent = `Loading model (${pct}%)`;
}

async function initViewer() {
  const canvas = document.querySelector('#lab-canvas');
  const stageFrame = document.querySelector('#viewer-stage');
  if (!canvas || !stageFrame) return;

  if (!hasWebGL()) {
    setLoader(100, true);
    showStageFallback(stageFrame, 'This browser cannot show 3D graphics (WebGL is off or missing). The picture shows the model; the posEye desktop app has its own viewer.');
    return;
  }

  const renderer = createRenderer(canvas);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 120);
  const controls = new OrbitControls(camera, canvas);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.minDistance = 1.1;
  controls.maxDistance = 18;
  controls.maxPolarAngle = Math.PI * 0.49;

  addStudioLighting(scene);

  const grid = new THREE.GridHelper(10, 20, 0x9e3816, 0x3b4451);
  grid.position.y = -0.01;
  grid.material.transparent = true;
  grid.material.opacity = 0.25;
  scene.add(grid);

  const contentRoot = new THREE.Group();
  scene.add(contentRoot);

  let activeKey = initialKey;
  let activeMode = 'pbr';
  let darkStage = true;
  let activeMesh = null;
  let activeCloud = null;

  // Draw only when something changed. Damping keeps changing the camera for a moment after a drag, which asks for the next frame.
  let queued = false;
  const requestRender = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {
      queued = false;
      controls.update();
      renderer.render(scene, camera);
    });
  };
  controls.addEventListener('change', requestRender);

  const resize = () => {
    const w = stageFrame.clientWidth;
    const h = stageFrame.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    requestRender();
  };
  const ro = new ResizeObserver(resize);
  ro.observe(stageFrame);
  resize();

  const applyRenderMode = () => {
    if (!activeMesh) return;

    if (activeMode === 'cloud' && !activeCloud) {
      const { points = 32000, pointSize = 0.036 } = MODELS[activeKey];
      activeCloud = buildVertexPointCloud(activeMesh, points);
      activeCloud.material.size = pointSize;
      contentRoot.add(activeCloud);
    }
    activeMesh.visible = activeMode !== 'cloud';
    if (activeCloud) activeCloud.visible = activeMode === 'cloud';

    activeMesh.traverse((obj) => {
      if (!obj.isMesh || !obj.material) return;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      mats.forEach((m) => {
        m.wireframe = activeMode === 'wireframe';
      });
    });

    if (activeMode === 'ortho') {
      camera.position.set(0.01, 7.6, 0.01);
      controls.target.set(0, 0.2, 0);
      controls.update();
    }
    requestRender();
  };

  const resetCamera = () => {
    const cfg = MODELS[activeKey];
    camera.position.set(...cfg.camera);
    controls.target.set(...(cfg.target || [0, 0.5, 0]));
    controls.update();
    requestRender();
  };

  const loadSelectedModel = async (key) => {
    activeKey = key;
    setLoader(10, false);
    clearStageFallback(stageFrame);
    stageFrame.querySelector('.stage-poster').hidden = key !== 'stage'; // The picture shows this model only.
    contentRoot.clear();
    activeMesh = null;
    requestRender();

    try {
      const gltf = await loadGLB(MODELS[key].file, (pct) => setLoader(pct, false));
      // Photogrammetry output is Z-up; Three.js is Y-up.
      gltf.scene.rotation.x = MODELS[key].zUp ? -Math.PI / 2 : 0;
      if (activeKey !== key) return; // Another model was chosen while this one was loading.
      const { root, stats } = normalizeModel(gltf.scene, 5.2);
      activeMesh = root;
      activeMesh.traverse((obj) => {
        if (!obj.isMesh) return;
        if (MODELS[key].unlit) {
          obj.castShadow = false;
          obj.material = new THREE.MeshBasicMaterial({ map: obj.material.map, side: THREE.DoubleSide, toneMapped: false });
        }
        if (obj.material.map) obj.material.map.anisotropy = renderer.capabilities.getMaxAnisotropy();
      });
      activeCloud = null;

      contentRoot.add(activeMesh);

      document.querySelector('#stat-verts').textContent = stats.vertices.toLocaleString();
      document.querySelector('#stat-tris').textContent = stats.triangles.toLocaleString();
      document.querySelector('#stat-meshes').textContent = String(stats.meshes);
      document.querySelector('#stat-source').textContent = MODELS[key].source;
      document.querySelector('#hud-model-title').textContent = MODELS[key].title;

      applyRenderMode();
      resetCamera();
      setLoader(100, true);
    } catch {
      if (activeKey !== key) return;
      setLoader(100, true);
      showStageFallback(stageFrame, 'The model could not be loaded. Check your connection and try again.', () => loadSelectedModel(key));
    }
  };

  document.querySelectorAll('[data-model]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('[data-model]').forEach((b) => b.setAttribute('aria-pressed', 'false'));
      btn.setAttribute('aria-pressed', 'true');
      loadSelectedModel(btn.dataset.model);
    });
  });

  document.querySelectorAll('[data-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('[data-mode]').forEach((b) => b.setAttribute('aria-pressed', 'false'));
      btn.setAttribute('aria-pressed', 'true');
      activeMode = btn.dataset.mode;
      applyRenderMode();
    });
  });

  document.querySelector('#btn-stage-theme')?.addEventListener('click', (e) => {
    darkStage = !darkStage;
    stageFrame.classList.toggle('is-dark', darkStage);
    e.currentTarget.textContent = darkStage ? 'Light background' : 'Dark background';
  });

  document.querySelector('#btn-reset-cam')?.addEventListener('click', resetCamera);

  window.addEventListener('keydown', (e) => {
    if ((e.key === 'r' || e.key === 'R') && !e.ctrlKey && !e.metaKey && !e.altKey) resetCamera();
  });

  // A browser may take the graphics context away, for example after the PC slept. Three.js rebuilds it; the page has to say so and redraw.
  canvas.addEventListener('webglcontextlost', () => showStageFallback(stageFrame, 'The browser paused 3D graphics. Reload the page if the model does not come back.'));
  canvas.addEventListener('webglcontextrestored', () => {
    clearStageFallback(stageFrame);
    requestRender();
  });

  document.querySelectorAll('[data-model]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.model === initialKey)));
  await loadSelectedModel(initialKey);
}

initViewer();
