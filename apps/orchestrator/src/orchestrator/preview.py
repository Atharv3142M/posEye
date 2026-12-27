"""Lightweight viewer previews."""

from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np

from orchestrator.geomap import _model_offset

# shortcut: orthophoto JPEG decodes the whole GeoTIFF; switch to windowed reads if previews run out of memory.
# shortcut: preview is JSON, about 40 bytes a point; move to a binary buffer if 200k points feel slow to load.


def cloud_preview(work_dir: Path, odm: Path, limit: int = 200_000) -> Path | None:
    from orchestrator.jobs import point_cloud_file

    laz = point_cloud_file(odm) if odm.is_dir() else None
    if laz is not None:
        return _laz_preview(work_dir, laz, _model_offset(work_dir), limit)

    cache = work_dir / "cloud_preview.json"
    if cache.is_file() and cache.stat().st_size > 20:
        return cache
    obj = next(odm.rglob("*.obj"), None) if odm.is_dir() else None
    if obj is None:
        return None

    kept: list[tuple[float, float, float]] = []
    seen = 0
    with obj.open("r", errors="ignore") as handle:
        for line in handle:
            if not line.startswith("v "):
                continue
            parts = line.split()
            if len(parts) < 4:
                continue
            try:
                point = (float(parts[1]), float(parts[2]), float(parts[3]))
            except ValueError:
                continue
            seen += 1
            if len(kept) < limit:
                kept.append(point)
            else:
                pick = random.randrange(seen)
                if pick < limit:
                    kept[pick] = point
    if not kept:
        return None

    flat: list[float] = []
    for x, y, z in kept:
        flat.extend((x, y, z))
    cache.write_text(json.dumps({"count": len(kept), "total": seen, "positions": flat}), encoding="utf-8")
    return cache


def _laz_preview(work_dir: Path, laz: Path, offset: list[float] | None, limit: int) -> Path | None:
    """Random sample of the full LAZ cloud, streamed in chunks. Points are moved into the mesh's frame, like the OBJ path."""
    cache = work_dir / "cloud_preview_laz.json"
    if cache.is_file() and cache.stat().st_size > 20:
        return cache
    import laspy

    rng = np.random.default_rng(0)
    xyz_parts: list[np.ndarray] = []
    rgb_parts: list[np.ndarray] = []
    with laspy.open(laz) as reader:
        total = reader.header.point_count
        keep = min(1.0, limit / max(total, 1))
        has_rgb = {"red", "green", "blue"} <= set(reader.header.point_format.dimension_names)
        for chunk in reader.chunk_iterator(1_000_000):
            pick = rng.random(len(chunk)) < keep
            if not pick.any():
                continue
            x, y = chunk.x[pick], chunk.y[pick]
            if offset:
                x, y = x - offset[0], y - offset[1]
            xyz_parts.append(np.column_stack((x, y, chunk.z[pick])))
            if has_rgb:
                rgb_parts.append(np.column_stack((chunk.red[pick], chunk.green[pick], chunk.blue[pick])))
    if not xyz_parts:
        return None

    xyz = np.vstack(xyz_parts)
    rgb = np.vstack(rgb_parts) if rgb_parts else None
    if len(xyz) > limit:
        pick = rng.choice(len(xyz), limit, replace=False)
        xyz = xyz[pick]
        rgb = rgb[pick] if rgb is not None else None

    data: dict[str, object] = {"count": len(xyz), "total": total, "positions": xyz.astype(np.float32).ravel().tolist()}
    if rgb is not None:
        # The engine writes 8-bit colours, so the scale follows the data; a 16-bit file goes up to 65535.
        data["colors"] = (rgb / (255.0 if rgb.max() <= 255 else 65535.0)).astype(np.float32).ravel().tolist()
    cache.write_text(json.dumps(data), encoding="utf-8")
    return cache


def orthophoto_preview(work_dir: Path, odm: Path) -> Path | None:
    cache = work_dir / "orthophoto_preview.jpg"
    if cache.is_file() and cache.stat().st_size > 20:
        return cache
    tif = next(odm.rglob("*orthophoto*.tif"), None) if odm.is_dir() else None
    if tif is None:
        return None
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        Image.MAX_IMAGE_PIXELS = 250_000_000
        with Image.open(tif) as image:
            image.thumbnail((2048, 2048))
            rgb = image.convert("RGB")
            rgb.save(cache, "JPEG", quality=80)
    except Exception:
        return None
    return cache if cache.is_file() else None
