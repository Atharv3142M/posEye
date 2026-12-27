/** Pure helpers for the in-app GCP frame tagger: image-fit pixel mapping, the observation draft, and export bookkeeping. */

/** Control points align the model. Checkpoints are kept from the engine and measured afterwards. */
export type Role = "control" | "checkpoint";
/** `key` is internal and never changes; `id` is the editable name written to the exported files. */
export type TagPoint = { key: string; id: string; x: string; y: string; z: string; role: Role };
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
  return { draft: bump(d, { points: [...d.points, { key, id: `GCP${n}`, x: "", y: "", z: "", role: "control" }], nextKey: d.nextKey + 1 }), key };
}

/** Edits one field of a point. Observations belong to the key, so renaming (even to an invalid or duplicate ID) keeps them. */
export function updatePoint(d: TagDraft, key: string, field: "id" | "x" | "y" | "z", value: string): TagDraft {
  return bump(d, { points: d.points.map((p) => (p.key === key ? { ...p, [field]: value } : p)) });
}

export function setRole(d: TagDraft, key: string, role: Role): TagDraft {
  return bump(d, { points: d.points.map((p) => (p.key === key ? { ...p, role } : p)) });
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
    return { id: p.id.trim(), x, y, z, role: p.role };
  });
  const observations = d.observations
    .filter((o) => o.pointKey in ids)
    .map((o) => ({ pointId: ids[o.pointKey], frame: o.frame, px: o.px, py: o.py }));
  if (observations.length === 0) errors.push("Mark at least one point on a frame before exporting.");
  return errors.length ? { errors } : { body: { crsHeader: d.crsHeader.trim(), points, observations }, errors };
}

// --- import ---------------------------------------------------------------------------------------

const COLUMNS: Record<"id" | "x" | "y" | "z" | "role", string[]> = {
  id: ["id", "name", "point", "point_id", "pointid", "label", "gcp"],
  x: ["x", "e", "east", "easting", "lon", "long", "longitude"],
  y: ["y", "n", "north", "northing", "lat", "latitude"],
  z: ["z", "h", "height", "elevation", "elev", "alt", "altitude"],
  role: ["role", "type"],
};
const isHeader = (line: string) => /^(epsg:\d+$|WGS84 UTM \d{1,2}[NS]$)/i.test(line) || line.includes("+proj");

/**
 * Adds the points of a file: a table with named columns, or gcp_list.txt / checkpoints.txt with their marks.
 * Columns must have names, because surveyors write both X, Y and Y, X. Changes nothing when anything is wrong.
 */
export function importPoints(d: TagDraft, text: string, frames: string[], role: Role = "control"): { draft: TagDraft; added: number; errors: string[] } {
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
  const errors: string[] = [];
  const found: Array<Omit<TagPoint, "key"> & { marks: Array<Omit<TagObservation, "pointKey">> }> = [];
  let crsHeader = d.crsHeader;
  if (!lines.length) errors.push("The file is empty.");
  else if (isHeader(lines[0])) {
    if (d.crsHeader.trim() && d.crsHeader.trim() !== lines[0]) errors.push(`The file uses ${lines[0]}, but this list uses ${d.crsHeader.trim()}. All points need the same coordinate system.`);
    crsHeader = lines[0];
    const places = new Map<string, (typeof found)[number]>();
    lines.slice(1).forEach((line, i) => {
      const [x, y, z, px, py, frame, id] = line.split(/\s+/);
      if (!frame || ![x, y, z, px, py].every((v) => Number.isFinite(Number(v)))) { errors.push(`Line ${i + 2} is not an observation.`); return; }
      if (!frames.includes(frame)) { errors.push(`Line ${i + 2}: ${frame} is not one of this project's frames.`); return; }
      const place = [x, y, z].map(Number).join(" ");
      let point = places.get(place);
      if (!point) { point = { id: id ?? `P${places.size + 1}`, x, y, z, role, marks: [] }; places.set(place, point); found.push(point); }
      if (!point.marks.some((m) => m.frame === frame)) point.marks.push({ frame, px: Number(px), py: Number(py) });
    });
  } else {
    const separator = [";", "\t", ","].find((s) => lines[0].includes(s)) ?? ",";
    const cells = (line: string) => line.split(separator).map((c) => c.trim().replace(/^"(.*)"$/, "$1"));
    const names = cells(lines[0]).map((c) => c.toLowerCase().replace(/\s*[[(].*$/, "").replace(/\s+/g, "_"));
    const at = Object.fromEntries(Object.entries(COLUMNS).map(([key, known]) => [key, names.findIndex((n) => known.includes(n))])) as Record<keyof typeof COLUMNS, number>;
    if ([at.id, at.x, at.y, at.z].includes(-1)) {
      errors.push("The first line must name the columns: id, x (or easting, longitude), y (or northing, latitude) and z (or height).");
    } else {
      lines.slice(1).forEach((line, i) => {
        const row = cells(line);
        const [x, y, z] = [at.x, at.y, at.z].map((c) => (separator === "," ? row[c] ?? "" : (row[c] ?? "").replace(",", ".")));
        if (![x, y, z].every((v) => v !== "" && Number.isFinite(Number(v)))) { errors.push(`Line ${i + 2}: X, Y and Z must be numbers.`); return; }
        const kind = at.role < 0 ? "" : (row[at.role] ?? "").toLowerCase();
        if (kind && !/^(control|gcp|check|checkpoint|check point)$/.test(kind)) { errors.push(`Line ${i + 2}: '${kind}' is neither control nor checkpoint.`); return; }
        found.push({ id: (row[at.id] ?? "").replace(/\s+/g, "_"), x, y, z, role: kind ? (kind.startsWith("check") ? "checkpoint" : "control") : role, marks: [] });
      });
    }
  }
  const taken = new Set(d.points.map((p) => p.id.trim()));
  for (const p of found) {
    if (taken.has(p.id)) errors.push(`${p.id || "A point without a name"} is already in the list.`);
    taken.add(p.id);
  }
  if (!errors.length && !found.length) errors.push("The file has no points.");
  if (errors.length) return { draft: d, added: 0, errors: errors.length > 8 ? [...errors.slice(0, 8), `And ${errors.length - 8} more.`] : errors };
  const points = found.map(({ marks: _, ...p }, i) => ({ ...p, key: `p${d.nextKey + i}` }));
  const observations = found.flatMap((p, i) => p.marks.map((m) => ({ pointKey: `p${d.nextKey + i}`, ...m })));
  return { draft: bump(d, { crsHeader, points: [...d.points, ...points], observations: [...d.observations, ...observations], nextKey: d.nextKey + found.length }), added: found.length, errors };
}

// --- export bookkeeping ---------------------------------------------------------------------------

export type ExportResult = {
  ok: boolean; errors: string[]; warnings: string[];
  summary: Record<string, any>; path: string | null;
  checkSummary?: Record<string, any> | null; checkPath?: string | null;
};
/** gcpPath and checkPath: the files "Validate and continue" submits, empty for none. fromTagger: they are the tagger's current export. */
export type Selection = { gcpPath: string; checkPath: string; fromTagger: boolean };
const NOTHING: Selection = { gcpPath: "", checkPath: "", fromTagger: false };

/**
 * Ties each export to the draft revision it was built from. Only one request runs at a time, so the server
 * writes exports in order; a response for an older revision is dropped, never shown and never selected.
 */
export class ExportSession {
  sel: Selection = NOTHING;
  result: ExportResult | null = null;
  errors: string[] = [];
  pending = false;
  revision = 0;

  constructor(private post: (body: object) => Promise<ExportResult>, private onChange: () => void = () => {}) {}

  /** The operator picked or typed a file themselves. It never goes together with one the tagger made. */
  chooseFile(path: string, role: Role = "control") {
    this.sel = { ...(this.sel.fromTagger ? NOTHING : this.sel), [role === "control" ? "gcpPath" : "checkPath"]: path };
    this.onChange();
  }

  /** Any draft edit: the shown export no longer matches, and its auto-selected file is unselected. */
  draftChanged(revision: number) {
    this.revision = revision;
    this.result = null;
    this.errors = [];
    if (this.sel.fromTagger) this.sel = NOTHING;
    this.onChange();
  }

  async export(draft: TagDraft): Promise<"busy" | "invalid" | "stale" | "ok" | "rejected" | "error"> {
    if (this.pending) return "busy";
    this.revision = draft.revision;
    const { body, errors } = exportBody(draft);
    this.result = null;
    this.errors = errors;
    if (!body) { this.onChange(); return "invalid"; }
    const started = draft.revision;
    this.pending = true;
    this.onChange();
    let res: ExportResult;
    try {
      res = await this.post(body);
    } catch (e) {
      this.pending = false;
      if (this.revision === started) this.errors = [String(e)];
      this.onChange();
      return "error";
    }
    this.pending = false;
    if (this.revision !== started) { this.onChange(); return "stale"; }
    this.result = res;
    if (res.ok) {
      // Auto-select only into an empty or tagger-owned selection: a file the operator chose (before or during) stays.
      if (this.sel.fromTagger || !(this.sel.gcpPath || this.sel.checkPath)) this.sel = { gcpPath: res.path ?? "", checkPath: res.checkPath ?? "", fromTagger: true };
    } else if (this.sel.fromTagger) {
      this.sel = NOTHING; // A failed export never leaves an earlier export selected.
    }
    this.onChange();
    return res.ok ? "ok" : "rejected";
  }
}

/** Saves a draft shortly after each edit. One save runs at a time, so an older draft can never land on top of a newer one. */
export class DraftSaver {
  error: string | null = null;
  private waiting: TagDraft | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private running: Promise<void> | null = null;

  constructor(private post: (draft: TagDraft) => Promise<unknown>, private onChange: () => void = () => {}, private delayMs = 400) {}

  edit(draft: TagDraft) {
    this.waiting = draft;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => void this.flush(), this.delayMs);
  }

  /** Saves what is waiting now, for example when the tagger closes. */
  flush(): Promise<void> {
    clearTimeout(this.timer);
    return (this.running ??= this.save().finally(() => { this.running = null; }));
  }

  private async save() {
    while (this.waiting) {
      const draft = this.waiting;
      this.waiting = null;
      let error: string | null = null;
      try { await this.post(draft); } catch (e) { error = String(e instanceof Error ? e.message : e); }
      if (error !== this.error) { this.error = error; this.onChange(); }
    }
  }
}
