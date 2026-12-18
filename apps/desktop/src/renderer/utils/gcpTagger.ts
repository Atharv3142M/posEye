/** Pure helpers for the in-app GCP frame tagger: image-fit pixel mapping, the observation draft, and export bookkeeping. */

/** `key` is internal and never changes; `id` is the editable name written to gcp_list.txt. */
export type TagPoint = { key: string; id: string; x: string; y: string; z: string };
export type TagObservation = { pointKey: string; frame: string; px: number; py: number };
/** `revision` increases on every edit, so an export can tell whether it still matches the draft. */
export type TagDraft = { crsHeader: string; points: TagPoint[]; observations: TagObservation[]; revision: number; nextKey: number };

export const emptyDraft = (): TagDraft => ({ crsHeader: "", points: [], observations: [], revision: 0, nextKey: 1 });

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

// --- draft edits: each returns a new draft with a higher revision ---------------------------------

const bump = (d: TagDraft, patch: Partial<TagDraft>): TagDraft => ({ ...d, ...patch, revision: d.revision + 1 });

export function setCrs(d: TagDraft, crsHeader: string): TagDraft {
  return bump(d, { crsHeader });
}

/** Adds a point with the next free default name; returns the draft and the new point's key. */
export function addPoint(d: TagDraft): { draft: TagDraft; key: string } {
  const key = `p${d.nextKey}`;
  let n = d.points.length + 1;
  while (d.points.some((p) => p.id.trim() === `GCP${n}`)) n++;
  return { draft: bump(d, { points: [...d.points, { key, id: `GCP${n}`, x: "", y: "", z: "" }], nextKey: d.nextKey + 1 }), key };
}

/** Edits one field of a point. Observations belong to the key, so renaming (even to an invalid or duplicate ID) keeps them. */
export function updatePoint(d: TagDraft, key: string, field: "id" | "x" | "y" | "z", value: string): TagDraft {
  return bump(d, { points: d.points.map((p) => (p.key === key ? { ...p, [field]: value } : p)) });
}

export function deletePoint(d: TagDraft, key: string): TagDraft {
  return bump(d, { points: d.points.filter((p) => p.key !== key), observations: d.observations.filter((o) => o.pointKey !== key) });
}

/** Place or move a point's observation on a frame: at most one per point per frame. */
export function placeObservation(d: TagDraft, pointKey: string, frame: string, px: number, py: number): TagDraft {
  return bump(d, { observations: [...d.observations.filter((o) => !(o.pointKey === pointKey && o.frame === frame)), { pointKey, frame, px, py }] });
}

export function removeObservation(d: TagDraft, pointKey: string, frame: string): TagDraft {
  return bump(d, { observations: d.observations.filter((o) => !(o.pointKey === pointKey && o.frame === frame)) });
}

/** Distinct frames each point is marked on, by point key. */
export function framesPerPoint(obs: TagObservation[]): Record<string, number> {
  const sets: Record<string, Set<string>> = {};
  for (const o of obs) (sets[o.pointKey] ??= new Set()).add(o.frame);
  return Object.fromEntries(Object.entries(sets).map(([k, v]) => [k, v.size]));
}

/** Problems with the point IDs as they would be written (trimmed), for showing beside the table and blocking export. */
export function pointIdErrors(points: TagPoint[]): string[] {
  const errors: string[] = [];
  const rows: Record<string, number[]> = {};
  points.forEach((p, i) => {
    const id = p.id.trim();
    if (!id) errors.push(`Row ${i + 1} has no point ID. Type the surveyed point's name.`);
    else if (/\s/.test(id)) errors.push(`Point ID '${id}' (row ${i + 1}) contains a space. Use a name without spaces, e.g. ${id.replace(/\s+/g, "_")}.`);
    else (rows[id] ??= []).push(i + 1);
  });
  for (const [id, r] of Object.entries(rows)) {
    if (r.length > 1) errors.push(`Point ID '${id}' is used by rows ${r.join(" and ")}. Rename one of them; each point needs its own ID.`);
  }
  return errors;
}

/** Request body for POST /jobs/{id}/gcp/export. Observations are written under each point's trimmed, validated ID. */
export function exportBody(d: TagDraft): { body?: { crsHeader: string; points: object[]; observations: object[] }; errors: string[] } {
  const errors = pointIdErrors(d.points);
  const ids: Record<string, string> = {};
  const points = d.points.map((p) => {
    const [x, y, z] = [p.x, p.y, p.z].map((v) => Number(v.trim() === "" ? NaN : v));
    if (![x, y, z].every(Number.isFinite)) errors.push(`${p.id.trim() || "Unnamed point"}: X, Y and Z must be numbers.`);
    ids[p.key] = p.id.trim();
    return { id: p.id.trim(), x, y, z };
  });
  const observations = d.observations
    .filter((o) => o.pointKey in ids)
    .map((o) => ({ pointId: ids[o.pointKey], frame: o.frame, px: o.px, py: o.py }));
  if (observations.length === 0) errors.push("Mark at least one point on a frame before exporting.");
  return errors.length ? { errors } : { body: { crsHeader: d.crsHeader.trim(), points, observations }, errors };
}

// --- export bookkeeping ---------------------------------------------------------------------------

export type ExportResult = { ok: boolean; errors: string[]; warnings: string[]; summary: Record<string, any>; path: string | null };
/** gcpPath: the file "Validate and continue" submits. taggerPath: set only while gcpPath is the tagger's current export. */
export type Selection = { gcpPath: string; taggerPath: string | null };

/**
 * Ties each export to the draft revision it was built from. Only one request runs at a time, so the server
 * writes exports in order; a response for an older revision is dropped, never shown and never selected.
 */
export class ExportSession {
  sel: Selection = { gcpPath: "", taggerPath: null };
  result: ExportResult | null = null;
  errors: string[] = [];
  pending = false;
  revision = 0;

  constructor(private post: (body: object) => Promise<ExportResult>, private onChange: () => void = () => {}) {}

  /** The operator picked or typed a file themselves. */
  chooseFile(path: string) {
    this.sel = { gcpPath: path, taggerPath: null };
    this.onChange();
  }

  /** Any draft edit: the shown export no longer matches, and its auto-selected file is unselected. */
  draftChanged(revision: number) {
    this.revision = revision;
    this.result = null;
    this.errors = [];
    if (this.sel.taggerPath !== null) this.sel = { gcpPath: this.sel.gcpPath === this.sel.taggerPath ? "" : this.sel.gcpPath, taggerPath: null };
    this.onChange();
  }

  async export(draft: TagDraft): Promise<"busy" | "invalid" | "stale" | "ok" | "rejected" | "error"> {
    if (this.pending) return "busy";
    this.revision = draft.revision;
    const { body, errors } = exportBody(draft);
    this.result = null;
    this.errors = errors;
    if (!body) { this.onChange(); return "invalid"; }
    const started = { revision: draft.revision, gcpPath: this.sel.gcpPath };
    this.pending = true;
    this.onChange();
    let res: ExportResult;
    try {
      res = await this.post(body);
    } catch (e) {
      this.pending = false;
      if (this.revision === started.revision) this.errors = [String(e)];
      this.onChange();
      return "error";
    }
    this.pending = false;
    if (this.revision !== started.revision) { this.onChange(); return "stale"; }
    this.result = res;
    if (res.ok && res.path) {
      // Never replace a file the operator chose while this export was running.
      if (this.sel.gcpPath === started.gcpPath) this.sel = { gcpPath: res.path, taggerPath: res.path };
    } else if (this.sel.taggerPath !== null) {
      // A failed export never leaves an earlier export selected.
      this.sel = { gcpPath: this.sel.gcpPath === this.sel.taggerPath ? "" : this.sel.gcpPath, taggerPath: null };
    }
    this.onChange();
    return res.ok ? "ok" : "rejected";
  }
}

// shortcut: drafts live in memory for this app session only (lost when posEye closes); persist to the job folder in a later slice.
const drafts = new Map<string, TagDraft>();
export const loadDraft = (jobId: string): TagDraft => drafts.get(jobId) ?? emptyDraft();
export const saveDraft = (jobId: string, d: TagDraft) => void drafts.set(jobId, d);
