import { initChrome } from '../lib/chrome.js';

initChrome();

const LAYERS = {
  desktop: {
    title: 'Desktop Shell & Viewer (apps/desktop)',
    summary: 'Electron 45 wraps the React 18 interface and the Three.js viewer. On startup it launches the local API with a token made for that session, starts Docker Desktop if needed and looks after the engine container.',
    facts: [
      ['Runtime', 'Electron 45, React 18, Three.js'],
      ['Origin Isolation', 'Custom poseye://app protocol handler'],
      ['IPC Channel', '127.0.0.1:8765 REST + WebSocket events'],
    ],
  },
  orchestrator: {
    title: 'Spatial Orchestrator API (apps/orchestrator)',
    summary: 'FastAPI server bound strictly to localhost:8765. Persists every job state to disk (job.json), executes Stages 1 to 3 sequentially in a worker thread pool, enforces Zip-Slip path sanitization on archive extraction, and streams stage/percent events over WebSockets.',
    facts: [
      ['Persistence', 'Atomic job.json project manifests'],
      ['API Security', 'Localhost bind + random bearer token'],
      ['Mesh Output', 'Origin-centred GLB via trimesh'],
    ],
  },
  pipeline: {
    title: 'Frame Extraction & Telemetry (apps/pipeline)',
    summary: 'Uses the bundled FFmpeg to read the video and extract stills, drops blurred and near-duplicate frames with OpenCV, and writes GPS positions from the SRT file into the kept frames, matched within 1.5 seconds.',
    facts: [
      ['Media Binary', 'Bundled ffmpeg.exe'],
      ['SRT Parsers', 'DJI and Autel formats'],
      ['Optional Masking', 'YOLOv8n, off by default'],
    ],
  },
  engine: {
    title: 'Reconstruction Engine (NodeODM)',
    summary: 'OpenDroneMap, running as a NodeODM container on localhost port 3000. It receives the kept frames, uses GPU feature extraction when Docker can see an NVIDIA GPU and the CPU otherwise, and returns a mesh, a LAZ point cloud and a GeoTIFF orthophoto.',
    facts: [
      ['Execution', '100% local Docker container runtime'],
      ['Acceleration', 'Optional NVIDIA GPU feature extraction, CPU otherwise'],
      ['Deliverables', 'OBJ mesh, LAZ point cloud, GeoTIFF map'],
    ],
  },
};

function initLayers() {
  const btns = document.querySelectorAll('[data-layer]');
  const titleEl = document.querySelector('#layer-title');
  const bodyEl = document.querySelector('#layer-body');
  const factsEl = document.querySelector('#layer-facts');
  if (!btns.length) return;

  const selectLayer = (key) => {
    const info = LAYERS[key];
    if (!info) return;
    btns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.layer === key)));
    titleEl.textContent = info.title;
    bodyEl.textContent = info.summary;
    factsEl.innerHTML = info.facts.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('');
  };

  btns.forEach((btn) => btn.addEventListener('click', () => selectLayer(btn.dataset.layer)));
  selectLayer('desktop');
}

initLayers();
