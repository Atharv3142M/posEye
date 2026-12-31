import { initChrome, reducedMotion } from '../lib/chrome.js';

initChrome();

const STAGES = [
  {
    id: 1,
    phase: 'Phase 1 : Ingest & Pre-processing',
    title: '01 / Video Probing & Validation',
    body: 'The bundled FFmpeg reads the file\'s duration, resolution, frame rate and codec.',
    component: 'apps/pipeline/probe.py',
    io: 'Drone MP4/MOV &rarr; Video metadata',
    fault: 'Stops with a message if the video cannot be read',
  },
  {
    id: 2,
    phase: 'Phase 1 : Ingest & Pre-processing',
    title: '02 / FFmpeg Frame Extraction',
    body: 'FFmpeg samples still frames, three per second by default, and records when each was taken.',
    component: 'apps/pipeline/extract.py',
    io: 'Video file &rarr; JPEG stills',
    fault: 'Stops with FFmpeg\'s message',
  },
  {
    id: 3,
    phase: 'Phase 1 : Ingest & Pre-processing',
    title: '03 / Laplacian Blur Filtering',
    body: 'OpenCV scores the sharpness of each frame and drops the blurred ones.',
    component: 'apps/pipeline/filters.py',
    io: 'Stills &rarr; Sharp stills',
    fault: 'Keeps the sharpest frames if too few pass',
  },
  {
    id: 4,
    phase: 'Phase 1 : Ingest & Pre-processing',
    title: '04 / Near-Duplicate Removal',
    body: 'Frames almost the same as the last one kept are dropped.',
    component: 'apps/pipeline/filters.py',
    io: 'Sharp stills &rarr; Distinct stills',
    fault: 'Keeps the sharpest frames if too few pass',
  },
  {
    id: 5,
    phase: 'Phase 1 : Ingest & Pre-processing',
    title: '05 / SRT Telemetry Parsing',
    body: 'Positions are read from DJI and Autel SRT files.',
    component: 'apps/pipeline/srt.py',
    io: 'SRT telemetry &rarr; Positions over time',
    fault: 'Continues at relative scale without telemetry',
  },
  {
    id: 6,
    phase: 'Phase 1 : Ingest & Pre-processing',
    title: '06 / EXIF GPS Injection',
    body: 'The position closest in time is written into each kept JPEG, within 1.5 seconds.',
    component: 'apps/pipeline/exif.py',
    io: 'Stills + positions &rarr; Geotagged stills',
    fault: 'Frames with no match stay untagged',
  },
  {
    id: 7,
    phase: 'Phase 1 : Ingest & Pre-processing',
    title: '07 / Optional Object Masking',
    body: 'Optional YOLOv8n masks leave people, vehicles and animals out of the reconstruction.',
    component: 'apps/pipeline/masks.py',
    io: 'Stills &rarr; Masks',
    fault: 'Skipped unless you turn it on',
  },
  {
    id: 8,
    phase: 'Phase 2 : Reconstruction',
    title: '08 / Engine Dispatch',
    body: 'Frames and masks go over localhost to the NodeODM container on your PC.',
    component: 'apps/orchestrator/nodeodm.py',
    io: 'Stills &rarr; Engine task',
    fault: 'Checks that the engine is running first',
  },
  {
    id: 9,
    phase: 'Phase 2 : Reconstruction',
    title: '09 / Reconstruction',
    body: 'OpenDroneMap solves the cameras, then builds the point cloud, mesh, texture and orthophoto.',
    component: 'NodeODM container',
    io: 'Engine task &rarr; Results archive',
    fault: 'Runs on the CPU if there is no usable NVIDIA GPU',
  },
  {
    id: 10,
    phase: 'Phase 3 : Spatial Outputs',
    title: '10 / Unpacking the Results',
    body: 'Every path in the results archive is checked before unpacking.',
    component: 'apps/orchestrator/jobs.py',
    io: 'Results archive &rarr; Project files',
    fault: 'Rejects entries that point outside the project',
  },
  {
    id: 11,
    phase: 'Phase 3 : Spatial Outputs',
    title: '11 / GLB Conversion',
    body: 'The mesh is moved to a local origin and written as model.glb.',
    component: 'apps/orchestrator/convert.py',
    io: 'Engine mesh &rarr; model.glb',
    fault: 'Reports an error if the mesh cannot be converted',
  },
];

const pillsContainer = document.querySelector('#hud-node-pills');
const hudPhase = document.querySelector('#hud-phase');
const hudTitle = document.querySelector('#hud-title');
const hudBody = document.querySelector('#hud-body');
const hudComponent = document.querySelector('#hud-component');
const hudIO = document.querySelector('#hud-io');
const hudFault = document.querySelector('#hud-fault');

function initPills() {
  if (!pillsContainer) return;
  pillsContainer.innerHTML = '';
  STAGES.forEach((stage, idx) => {
    const pill = document.createElement('button');
    pill.type = 'button';
    pill.className = `pipeline-node-pill ${idx === 0 ? 'active' : ''}`;
    pill.dataset.stageId = String(stage.id);
    pill.textContent = String(stage.id).padStart(2, '0');
    pill.setAttribute('aria-label', `Jump to stage ${stage.id}: ${stage.title}`);
    pill.addEventListener('click', () => {
      const targetCard = document.querySelector(`#stage-card-${stage.id}`);
      if (targetCard) {
        targetCard.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'center' });
      }
    });
    pillsContainer.appendChild(pill);
  });
}

function updateHUD(stage) {
  if (!stage) return;
  if (hudPhase) hudPhase.textContent = stage.phase;
  if (hudTitle) hudTitle.textContent = stage.title;
  if (hudBody) hudBody.innerHTML = stage.body;
  if (hudComponent) hudComponent.textContent = stage.component;
  if (hudIO) hudIO.innerHTML = stage.io;
  if (hudFault) hudFault.textContent = stage.fault;

  document.querySelectorAll('.pipeline-node-pill').forEach((pill) => {
    const isActive = pill.dataset.stageId === String(stage.id);
    pill.classList.toggle('active', isActive);
  });
}

function initScrollExperience() {
  const cards = document.querySelectorAll('.pipeline-stage-card');
  if (!cards.length) return;

  // A card is current while it crosses the middle fifth of the window.
  const observer = new IntersectionObserver((entries) => {
    const entry = entries.find((x) => x.isIntersecting);
    if (!entry) return;
    cards.forEach((c) => c.classList.toggle('is-active', c === entry.target));
    updateHUD(STAGES.find((stage) => stage.id === Number(entry.target.dataset.stage)));
  }, { rootMargin: '-40% 0px -40% 0px' });
  cards.forEach((card) => observer.observe(card));
}

function initEstimator() {
  const durInput = document.querySelector('#est-duration');
  const rateInput = document.querySelector('#est-rate');
  const keepInput = document.querySelector('#est-keep');
  const rawOut = document.querySelector('#est-raw');
  const keptOut = document.querySelector('#est-kept');

  if (!durInput || !rateInput || !keepInput) return;

  const update = () => {
    const seconds = Math.max(5, Number(durInput.value) || 60);
    const fpsSample = Math.max(0.2, Number(rateInput.value) || 3);
    const keepPct = Math.min(100, Math.max(10, Number(keepInput.value) || 30));
    const raw = Math.round(seconds * fpsSample);
    const kept = Math.max(1, Math.round(raw * (keepPct / 100)));
    if (rawOut) rawOut.textContent = `${raw} frames`;
    if (keptOut) keptOut.textContent = `${kept} frames`;
  };

  [durInput, rateInput, keepInput].forEach((el) => el.addEventListener('input', update));
  update();
}

initPills();
initScrollExperience();
initEstimator();
