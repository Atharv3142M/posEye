// Frames drawn and their average draw time, read by the viewer checks (window.__posEyeRender).
const renderStats = { frames: 0, avgMs: 0 };
export function noteRender(ms: number) {
  renderStats.frames += 1;
  renderStats.avgMs = renderStats.avgMs ? renderStats.avgMs * 0.9 + ms * 0.1 : ms;
  (window as unknown as { __posEyeRender?: unknown }).__posEyeRender = renderStats;
}
