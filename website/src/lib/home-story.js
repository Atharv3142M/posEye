// Loaded on demand by the home page: GSAP ScrollTrigger + Three.js + the castle GLB.
import { gsap } from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { createCastleScene, scanAt } from './castle-scene.js';

gsap.registerPlugin(ScrollTrigger);

// Where each chapter lands on the camera path. Scroll is mapped piecewise through these anchors, so the
// pose always matches the chapter on screen whatever the viewport height.
const ANCHORS = [
  ['#capture', 0.3],
  ['#reconstruct', 0.45],
  ['.chapter-interlude', 0.62],
  ['#inspect', 0.9],
];

export async function startStory({ story, stage, canvas, chapters }) {
  const castle = await createCastleScene(canvas, { maxPixelRatio: 1.5 });

  let target = 0;
  let current = 0;
  let raf = 0;
  let visible = true;
  let alive = true;
  const look = { x: 0, y: 0, tx: 0, ty: 0 };

  const phaseOf = (p) => {
    const s = scanAt(p);
    return s >= 1 ? 'points' : s > 0 ? 'sweep' : 'stone';
  };

  // Damped toward the scroll position and pointer, then stops: no render loop while idle or offscreen.
  const frame = () => {
    raf = 0;
    const d = target - current;
    current = Math.abs(d) < 0.0004 ? target : current + d * 0.14;
    look.x += (look.tx - look.x) * 0.1;
    look.y += (look.ty - look.y) * 0.1;
    const lookSettled = Math.abs(look.tx - look.x) < 0.001 && Math.abs(look.ty - look.y) < 0.001;
    castle.setParallax(look.x, look.y);
    castle.render(current);
    stage.style.setProperty('--p', current.toFixed(4));
    const phase = phaseOf(current);
    if (stage.dataset.phase !== phase) stage.dataset.phase = phase;
    if ((current !== target || !lookSettled) && visible && alive) raf = requestAnimationFrame(frame);
  };
  const requestRender = () => {
    if (!raf && visible && alive) raf = requestAnimationFrame(frame);
  };

  const resize = () => {
    castle.setSize(stage.clientWidth, stage.clientHeight);
    if (alive) castle.render(current);
  };
  const ro = new ResizeObserver(resize);
  ro.observe(stage);

  // Piecewise map from scroll position to the one normalized progress value.
  let marks = [];
  const measure = (self) => {
    const pts = [[self.start, 0]];
    for (const [sel, p] of ANCHORS) {
      const el = chapters.querySelector(sel);
      if (!el) continue;
      const y = el.getBoundingClientRect().top + window.scrollY - 72;
      pts.push([Math.min(Math.max(y, self.start), self.end), p]);
    }
    pts.push([self.end, 1]);
    marks = pts.sort((a, b) => a[0] - b[0]);
  };
  const toProgress = (scroll) => {
    if (!marks.length || scroll <= marks[0][0]) return 0;
    for (let i = 1; i < marks.length; i += 1) {
      const [y1, p1] = marks[i];
      const [y0, p0] = marks[i - 1];
      if (scroll <= y1) return y1 > y0 ? p0 + ((scroll - y0) / (y1 - y0)) * (p1 - p0) : p1;
    }
    return 1;
  };

  const trigger = ScrollTrigger.create({
    trigger: story,
    start: 'top 72px',
    end: 'bottom bottom',
    onRefresh: (self) => measure(self),
    onUpdate: (self) => {
      target = toProgress(self.scroll());
      requestRender();
    },
  });
  measure(trigger);
  target = toProgress(trigger.scroll());
  current = target;

  // The headline stretches and lifts away as the flight begins: the page's one kinetic type move.
  const hero = story.querySelector('.hero');
  const lines = hero ? [...hero.querySelectorAll('.hero-line')] : [];
  const foot = hero?.querySelector('.hero-foot');
  const heroTl = gsap.timeline({
    scrollTrigger: { trigger: hero, start: 'top 72px', end: 'bottom 30%', scrub: 0.6 },
  });
  heroTl
    .to(lines, { scaleY: 1.55, yPercent: -40, opacity: 0, ease: 'power2.in', stagger: 0.08 }, 0)
    .to(foot, { opacity: 0, y: -30, ease: 'power1.in', duration: 0.5 }, 0);

  // Outputs come in on a hard horizontal wipe, echoing the scan line.
  const outputs = document.querySelector('.outputs');
  const wipe = outputs
    ? gsap.fromTo(
        outputs,
        { clipPath: 'inset(22% 0% 0% 0%)' },
        { clipPath: 'inset(0% 0% 0% 0%)', ease: 'none', scrollTrigger: { trigger: outputs, start: 'top bottom', end: 'top 25%', scrub: true } },
      )
    : null;

  const onPointer = (e) => {
    look.tx = (e.clientX / window.innerWidth) * 2 - 1;
    look.ty = (e.clientY / window.innerHeight) * 2 - 1;
    if (current > 0.84) requestRender();
  };
  window.addEventListener('pointermove', onPointer, { passive: true });

  const io = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) requestRender();
  });
  io.observe(story);

  const destroy = () => {
    if (!alive) return;
    alive = false;
    cancelAnimationFrame(raf);
    trigger.kill();
    heroTl.scrollTrigger?.kill();
    heroTl.kill();
    gsap.set([...lines, foot].filter(Boolean), { clearProps: 'all' });
    if (wipe) {
      wipe.scrollTrigger?.kill();
      wipe.kill();
      gsap.set(outputs, { clearProps: 'clipPath' });
    }
    window.removeEventListener('pointermove', onPointer);
    ro.disconnect();
    io.disconnect();
    canvas.removeEventListener('webglcontextlost', onLost);
    window.removeEventListener('pagehide', destroy);
    castle.dispose();
    story.classList.remove('has-scene');
    document.documentElement.classList.remove('js-scene');
  };
  // Context loss: fall back to the poster rather than trying to rebuild the scene.
  function onLost(e) {
    e.preventDefault();
    destroy();
  }
  canvas.addEventListener('webglcontextlost', onLost);
  window.addEventListener('pagehide', destroy);

  resize();
  await castle.warm();
  resize();
  ScrollTrigger.refresh();
  story.classList.add('has-scene');
  return { destroy };
}
