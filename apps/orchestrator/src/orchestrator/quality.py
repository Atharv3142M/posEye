"""Quality summary of a finished project: what went in, what the engine did with it, and what is known about accuracy.

Every number here comes from the engine's files, the frame record or the checkpoints. Nothing is combined into a score.
Docs/QUALITY_REPORT.md says what each number does and does not mean.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.errors import RasterioError

from orchestrator.cameras import height_agreement
from orchestrator.eligibility import assess
from orchestrator.geomap import DRIVER, _orthophoto_file
from orchestrator.manifest import trace

DRIFT_M = 6.0  # the frame benchmark counts a camera further than this from its GPS position as a bent path
MIN_CHECKPOINTS = 30  # ASPRS 2023 asks for this many independent points
PREVIEW_PIXELS = 2048  # coverage is counted on a picture no larger than this, which is exact enough for a fraction


def _lenses(odm: Path) -> list[dict[str, Any]]:
    """The camera models the engine estimated, with how many frames each one covers."""
    try:
        models = json.loads((odm / "cameras.json").read_text(encoding="utf-8"))
        shots = json.loads((odm / "odm_report" / "shots.geojson").read_text(encoding="utf-8"))["features"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    used: dict[str, int] = {}
    for feature in shots:
        name = str(feature.get("properties", {}).get("camera", "")).removeprefix("v2 ")  # the key cameras.json uses
        used[name] = used.get(name, 0) + 1
    found = []
    for key, model in models.items() if isinstance(models, dict) else []:
        if not isinstance(model, dict):
            continue
        found.append({
            "name": " ".join(key.split()), "frames": used.get(key, 0), "projection": model.get("projection_type"),
            "widthPx": model.get("width"), "heightPx": model.get("height"),
            "focal": model.get("focal_x", model.get("focal")), "principalPoint": [model.get("c_x"), model.get("c_y")]
            if "c_x" in model else None,
            "distortion": {k: model[k] for k in ("k1", "k2", "k3", "p1", "p2") if k in model},
        })
    return sorted(found, key=lambda m: -m["frames"])


def _coverage(work_dir: Path) -> dict[str, Any] | None:
    """Area of the orthophoto that has a picture, and how much of its bounding rectangle that is."""
    path = _orthophoto_file(work_dir)
    if path is None:
        return None
    try:
        with rasterio.open(path, driver=DRIVER) as src:
            if not src.crs or src.crs.linear_units_factor[1] <= 0:
                return None
            scale = max(1, math.ceil(max(src.width, src.height) / PREVIEW_PIXELS))
            shape = (max(1, src.height // scale), max(1, src.width // scale))
            mask = src.dataset_mask(out_shape=shape) > 0
            pixel_m2 = abs(src.transform.a * src.transform.e) * src.crs.linear_units_factor[1] ** 2 * scale * scale
    except RasterioError:
        return None
    covered = int(mask.sum())
    return {"areaM2": round(covered * pixel_m2, 1), "fractionOfBounds": round(covered / mask.size, 4), "pixelM2": round(pixel_m2, 4)}


def _offsets(frames: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    values = [f["offsetM"] for f in frames or [] if f.get("offsetM") is not None]
    if not values:
        return None
    return {
        "count": len(values), "medianM": round(float(np.median(values)), 3),
        "p95M": round(float(np.percentile(values, 95)), 3), "maxM": round(float(max(values)), 3),
        "thresholdM": DRIFT_M, "beyondThresholdCount": sum(v > DRIFT_M for v in values),
    }


def _checkpoint_points(report: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The measured checkpoints with their places and errors. None for a record that has no places, so the spread is not judged."""
    points = [{"id": str(p["id"]), "x": p["x"], "y": p["y"], "error3D": p.get("error3D")}
              for p in report.get("points") or [] if "x" in p and "y" in p and p.get("error3D") is not None]
    return points or None


def build(job: Any, manifest: dict[str, Any], frames: list[dict[str, Any]] | None) -> dict[str, Any]:
    """The report as a dict. `frames` are the map's frame positions, or None when the project has no position on Earth."""
    odm = job.work_dir / "odm"
    record = manifest.get("frames") or {}
    counts = record.get("counts") or {}
    rejected = {k: v for k, v in counts.items() if k != "kept"}
    engine = manifest.get("engine") or {}
    checkpoint = job.accuracy.get("checkpointReport") or {}
    offsets = _offsets(frames)
    placed = sum(1 for f in frames or [] if f.get("solved"))
    unplaced_gps = sum(1 for f in frames or [] if f.get("solved") is None and f.get("gps") is not None)
    lenses = _lenses(odm)
    coverage = _coverage(job.work_dir)
    # The project's own record of the camera-height check, used when the solved cameras are not in the folder any more.
    heights = height_agreement(job.work_dir) or (manifest.get("alignment") or {}).get("heightAgreement")

    warnings: list[str] = []
    if not job.is_georeferenced:
        warnings.append("This project has no position on Earth. Distances are in model units, not metres.")
    if offsets and offsets["beyondThresholdCount"]:
        warnings.append(
            f"{offsets['beyondThresholdCount']} of {offsets['count']} cameras lie more than {DRIFT_M:g} m from their GPS position "
            f"(largest {offsets['maxM']:.1f} m). The model may be bent. Check the 3D view and the checkpoints before you use it.")
    if heights and heights["status"] == "warn":
        warnings.append(heights["message"])
    if unplaced_gps:
        warnings.append(f"The engine did not place {unplaced_gps} of the frames that have a GPS position.")
    if job.gcp.get("status") == "submitted" and job.gcp.get("engineResiduals") == "missing":
        warnings.append("A GCP file was submitted, but the engine reported no GCP residuals. Do not assume the model was aligned to them.")
    if not job.gcp.get("check"):
        warnings.append("No checkpoints were given. Nothing independent checks this model.")
    elif job.accuracy.get("checkpoints") and job.accuracy["checkpoints"]["count"] < MIN_CHECKPOINTS:
        warnings.append(f"Only {job.accuracy['checkpoints']['count']} checkpoints could be measured. Mapping standards ask for at least {MIN_CHECKPOINTS}.")
    if checkpoint.get("problem"):
        warnings.append(f"The checkpoints could not be compared: {checkpoint['problem']}")
    warnings.extend(checkpoint.get("warnings") or [])

    return {
        "schema": "poseye.quality-report", "schemaVersion": 1, "projectId": job.id, "name": job.name,
        "note": "Facts the engine and the frames recorded. There is no overall score: judge the model by its numbers.",
        "processing": {
            "preset": job.preset, "engineVersion": engine.get("engineVersion"), "image": (engine.get("image") or {}).get("digests"),
            "processingSeconds": job.duration_s, "resumes": len(job.resumes),
        },
        "frames": {
            "sampled": sum(counts.values()) if counts else None, "kept": counts.get("kept"), "rejected": rejected or None,
            "blurThreshold": (record.get("selection") or {}).get("blurThreshold"),
            "minMovement": (record.get("selection") or {}).get("minMovement"),
            "placedByEngine": placed if frames is not None else None,
            "gpsButNotPlaced": unplaced_gps if frames is not None else None,
        },
        "cameras": {"count": sum(m["frames"] for m in lenses) or None, "models": lenses},
        "trace": trace(manifest),
        "gpsAgreement": offsets,
        "heightAgreement": heights,
        "coverage": coverage,
        "accuracy": {
            "controlPoints": job.accuracy.get("controlPoints"), "checkpoints": job.accuracy.get("checkpoints"),
            "checkpointValidation": job.accuracy.get("checkpointValidation"),
            "submittedCheckpoints": checkpoint.get("submitted"),
        },
        "measurementEligibility": assess(
            georeferenced=bool(job.is_georeferenced), checkpoints=job.accuracy.get("checkpoints"),
            checkpoint_problem=bool(checkpoint.get("problem")), heights=heights, gps=offsets, coverage=coverage,
            checkpoint_points=_checkpoint_points(checkpoint), survey_crs=checkpoint.get("surveyCrs")),
        "warnings": warnings,
        "exports": manifest.get("outputs") or [],
        # What the project's own record says about the flight and the run. Only names, hashes and sizes: no paths.
        "captureCheck": manifest.get("captureCheck"),
        "alignment": manifest.get("alignment"),
        "inputs": {key: {"sha256": value.get("sha256"), "bytes": value.get("bytes")}
                   for key, value in (manifest.get("inputs") or {}).items() if isinstance(value, dict)},
    }


def render_html(report: dict[str, Any]) -> str:
    """One page with no outside links, readable without the app."""
    def e(value: Any) -> str:
        return html.escape(str(value))

    def rows(pairs: list[tuple[str, Any]]) -> str:
        return "".join(f"<tr><th scope='row'>{e(k)}</th><td>{e('—' if v is None else str(v))}</td></tr>" for k, v in pairs)

    def table(title: str, pairs: list[tuple[str, Any]]) -> str:
        return f"<section><h2>{e(title)}</h2><table>{rows(pairs)}</table></section>"

    fr, pr, ca, ga, cv, ac = (report[k] or {} for k in ("frames", "processing", "cameras", "gpsAgreement", "coverage", "accuracy"))
    warnings = "".join(f"<li>{e(w)}</li>" for w in report["warnings"]) or "<li>None</li>"
    models = "".join(
        f"<tr><td>{e(m['name'])}</td><td>{m['frames']}</td><td>{e(m['projection'])}</td><td>{e(m['widthPx'])} × {e(m['heightPx'])}</td>"
        f"<td>{e(m['focal'])}</td><td>{e(', '.join(f'{k} {v:.5g}' for k, v in m['distortion'].items()))}</td></tr>"
        for m in ca.get("models") or [])
    exports = "".join(f"<tr><td>{e(x['name'])}</td><td>{x.get('bytes')}</td><td><code>{e(x.get('sha256'))}</code></td></tr>" for x in report["exports"])
    cp = ac.get("checkpoints") or {}
    eligibility = report.get("measurementEligibility") or {}
    kind_rows = "".join(f"<tr><th scope='row'>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in (eligibility.get("measurements") or {}).items())
    kind_rows += f"<tr><th scope='row'>Height reference</th><td>{e(eligibility.get('heightReference') or 'unknown: not assessed')}</td></tr>"
    reasons = "".join(f"<li>{e(r)}</li>" for r in eligibility.get("reasons") or []) or "<li>None</li>"
    capture = report.get("captureCheck") or {}
    capture_rows = "".join(
        f"<tr><th scope='row'>{e(c.get('label'))}</th><td>{e(c.get('status'))}</td><td>{e(c.get('detail'))}</td></tr>"
        for c in capture.get("checks") or []) or "<tr><td colspan='3'>Not recorded for this project</td></tr>"
    alignment = report.get("alignment") or {}
    heights = alignment.get("heightAgreement") or {}
    align_rows = rows([(k, heights[k]) for k in ("status", "reason", "medianM", "spreadM", "cameras") if k in heights]) or "<tr><td>Not recorded</td></tr>"
    trace = report.get("trace") or {}
    outs = "".join(f"<tr><td>{e(name)}</td><td><code>{e(sha)}</code></td></tr>" for name, sha in (trace.get("outputs") or {}).items()) or "<tr><td colspan='2'>None</td></tr>"
    inputs = "".join(f"<tr><td>{e(k)}</td><td>{e(v.get('bytes'))}</td><td><code>{e(v.get('sha256'))}</code></td></tr>"
                     for k, v in (report.get("inputs") or {}).items()) or "<tr><td colspan='3'>None</td></tr>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Quality summary: {e(report['name'])}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;color:#1a1a1a}}
table{{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}}th,td{{text-align:left;padding:.3rem .5rem;border-bottom:1px solid #ddd;vertical-align:top}}
th[scope=row]{{width:14rem;font-weight:600}}h2{{font-size:1.1rem;margin-top:1.8rem}}.note{{color:#555}}code{{word-break:break-all;font-size:.8rem}}</style>
</head><body>
<h1>Quality summary: {e(report['name'])}</h1>
<p class="note">{e(report['note'])}</p>
<section><h2>Warnings</h2><ul>{warnings}</ul></section>
{table('Processing', [('Quality preset', pr.get('preset')), ('Engine', pr.get('engineVersion')), ('Engine image', pr.get('image')), ('Processing time (s)', pr.get('processingSeconds')), ('Resumed', pr.get('resumes'))])}
{table('Frames', [('Sampled', fr.get('sampled')), ('Kept', fr.get('kept')), ('Blur threshold', fr.get('blurThreshold')), ('Minimum movement', fr.get('minMovement')), ('Rejected', ', '.join(f'{k}: {v}' for k, v in (fr.get('rejected') or {}).items()) or None), ('Placed by the engine', fr.get('placedByEngine')), ('GPS but not placed', fr.get('gpsButNotPlaced'))])}
<section><h2>Cameras</h2><p>Frames by camera model. The lens values were estimated by the engine; they are not a calibration.</p>
<table><tr><th>Model</th><th>Frames</th><th>Projection</th><th>Size (px)</th><th>Focal</th><th>Distortion</th></tr>{models or "<tr><td colspan='6'>None</td></tr>"}</table></section>
{table('Camera to GPS', [('Cameras compared', ga.get('count')), ('Median (m)', ga.get('medianM')), ('95th percentile (m)', ga.get('p95M')), ('Largest (m)', ga.get('maxM')), (f'Beyond {DRIFT_M:g} m', ga.get('beyondThresholdCount'))])}
<section><h2>Measurement status</h2><p>What the quality report lets each measurement claim. A withheld kind has no numbers in the app or the exports.</p>
<table>{kind_rows or "<tr><td colspan='2'>Not known</td></tr>"}</table><h3>Why</h3><ul>{reasons}</ul></section>
<section><h2>Capture check</h2><p class="note">{e(capture.get('confidence') or 'Measured before processing, on the frames sampled.')}</p>
<table><tr><th>Check</th><th>Status</th><th>What was measured</th></tr>{capture_rows}</table></section>
<section><h2>Alignment</h2><table>{align_rows}</table></section>
<section><h2>Inputs</h2><table><tr><th>Input</th><th>Bytes</th><th>SHA-256</th></tr>{inputs}</table></section>
<section><h2>Trace</h2><p class="muted small">Which inputs, kept frames, settings and engine made each output. It records what was used; it does not show how the engine combined them.</p>
<table><tr><th>Kept frames</th><td>{e(trace.get('keptFrames'))}</td></tr><tr><th>Engine</th><td>{e(trace.get('engineVersion'))}</td></tr>
<tr><th>Engine image</th><td><code>{e(trace.get('engineImage'))}</code></td></tr></table>
<table><tr><th>Output</th><th>SHA-256</th></tr>{outs}</table></section>
{table('Coverage', [('Picture area (m²)', cv.get('areaM2')), ('Share of its bounding box', None if cv.get('fractionOfBounds') is None else f"{cv['fractionOfBounds']:.1%}")])}
{table('Accuracy at checkpoints', [('Checkpoints submitted', ac.get('submittedCheckpoints')), ('Measured', cp.get('count')), ('Horizontal RMS (m)', cp.get('rmsXY')), ('Height RMS (m)', cp.get('rmsZ')), ('Together RMS (m)', cp.get('rms3D')), ('Largest (m)', cp.get('max3D')), ('Far off the rest', ', '.join(o['id'] for o in cp.get('outliers') or []) or None)])}
<section><h2>Files</h2><table><tr><th>Name</th><th>Bytes</th><th>SHA-256</th></tr>{exports or "<tr><td colspan='3'>None</td></tr>"}</table></section>
</body></html>
"""
