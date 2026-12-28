/** The inspector can be dragged or resized from the keyboard between these widths, in pixels. */
export const INSPECTOR_MIN = 240;
export const INSPECTOR_MAX = 520;
export const INSPECTOR_DEFAULT = 288;
export const INSPECTOR_STEP = 16;

export function clampInspectorWidth(width: number): number {
  if (!Number.isFinite(width)) return INSPECTOR_DEFAULT;
  return Math.min(INSPECTOR_MAX, Math.max(INSPECTOR_MIN, Math.round(width)));
}

/** A keyboard key on the resize handle: arrows move by a step, Home and End go to the limits. */
export function widthAfterKey(width: number, key: string): number | null {
  if (key === "ArrowLeft") return clampInspectorWidth(width + INSPECTOR_STEP);
  if (key === "ArrowRight") return clampInspectorWidth(width - INSPECTOR_STEP);
  if (key === "Home") return INSPECTOR_MAX;
  if (key === "End") return INSPECTOR_MIN;
  return null;
}
