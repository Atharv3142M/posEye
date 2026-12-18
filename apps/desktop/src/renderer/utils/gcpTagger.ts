/** Pure helpers for the in-app GCP frame tagger: image-fit pixel mapping and the observation draft. */

export type TagPoint = { id: string; x: string; y: string; z: string };
export type TagObservation = { pointId: string; frame: string; px: number; py: number };
export type TagDraft = { crsHeader: string; points: TagPoint[]; observations: TagObservation[] };

export type Fit = { scale: number; offsetX: number; offsetY: number };

/** Where an image of natural size (w, h) lands inside a box with `object-fit: contain` (scaled, centred, letterboxed). */
export function containFit(w: number, h: number, boxW: number, boxH: number): Fit {
  const scale = Math.min(boxW / w, boxH / h);
  return { scale, offsetX: (boxW - w * scale) / 2, offsetY: (boxH - h * scale) / 2 };
}

/**
 * Click position relative to the element box -> original image pixels, or null when the click
 * falls in the letterbox outside the image.
 */
export function boxToImage(bx: number, by: number, w: number, h: number, boxW: number, boxH: number): { px: number; py: number } | null {
  const f = containFit(w, h, boxW, boxH);
  const px = (bx - f.offsetX) / f.scale;
  const py = (by - f.offsetY) / f.scale;
  if (!(px >= 0 && py >= 0 && px <= w && py <= h)) return null;
  // Two decimals: sub-pixel, and far finer than a click can be.
  return { px: Math.round(px * 100) / 100, py: Math.round(py * 100) / 100 };
}

/** Original image pixels -> position in the element box (for drawing markers). */
export function imageToBox(px: number, py: number, w: number, h: number, boxW: number, boxH: number): { bx: number; by: number } {
  const f = containFit(w, h, boxW, boxH);
  return { bx: f.offsetX + px * f.scale, by: f.offsetY + py * f.scale };
}

/** Place or move a point's observation on a frame: at most one per point per frame. */
export function placeObservation(obs: TagObservation[], pointId: string, frame: string, px: number, py: number): TagObservation[] {
  return [...obs.filter((o) => !(o.pointId === pointId && o.frame === frame)), { pointId, frame, px, py }];
}

export function removeObservation(obs: TagObservation[], pointId: string, frame: string): TagObservation[] {
  return obs.filter((o) => !(o.pointId === pointId && o.frame === frame));
}

/** Distinct frames each point is marked on. */
export function framesPerPoint(obs: TagObservation[]): Record<string, number> {
  const sets: Record<string, Set<string>> = {};
  for (const o of obs) (sets[o.pointId] ??= new Set()).add(o.frame);
  return Object.fromEntries(Object.entries(sets).map(([k, v]) => [k, v.size]));
}

/** Request body for POST /jobs/{id}/gcp/export; obviously bad point rows are reported here, the server validates the rest. */
export function exportBody(draft: TagDraft): { body?: object; errors: string[] } {
  const errors: string[] = [];
  const points = draft.points.map((p) => {
    const [x, y, z] = [p.x, p.y, p.z].map((v) => Number(v.trim() === "" ? NaN : v));
    if (![x, y, z].every(Number.isFinite)) errors.push(`${p.id || "Unnamed point"}: X, Y and Z must be numbers.`);
    return { id: p.id.trim(), x, y, z };
  });
  const known = new Set(points.map((p) => p.id));
  const observations = draft.observations.filter((o) => known.has(o.pointId));
  if (observations.length === 0) errors.push("Mark at least one point on a frame before exporting.");
  return errors.length ? { errors } : { body: { crsHeader: draft.crsHeader.trim(), points, observations }, errors };
}

// shortcut: drafts live in memory for this app session only (lost when posEye closes); persist to the job folder in a later slice.
const drafts = new Map<string, TagDraft>();
export const loadDraft = (jobId: string): TagDraft => drafts.get(jobId) ?? { crsHeader: "", points: [], observations: [] };
export const saveDraft = (jobId: string, d: TagDraft) => void drafts.set(jobId, d);
