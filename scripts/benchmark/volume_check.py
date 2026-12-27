"""Check a volume on a real engine run: posEye's code against an independent calculation on the 5 cm grid.

Run with the engine outputs of scripts/benchmark/reconstruct.py as WORK (the folder that holds odm/). Expects a 60 m square at the centre of the footprint.
"""
import json, math
from pathlib import Path
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.features import geometry_mask
from rasterio.warp import transform_bounds
from orchestrator import annotations, terrain
from orchestrator.terrain import height_files

WORK = Path("/home/user/data/work14")
dsm_path = next((WORK / "odm").rglob("dsm.tif"))
dtm_path = next((WORK / "odm").rglob("dtm.tif"))
with rasterio.open(dsm_path) as src:
    crs, tr, shape = src.crs, src.transform, src.shape
    left, bottom, right, top = src.bounds
    cx, cy = (left + right) / 2, (bottom + top) / 2
    print("crs", crs.to_epsg(), "cell", tr.a, "shape", shape, "bounds", src.bounds)

# A 60 m square centred on the footprint.
half = 30.0
outline = [(cx - half, cy + half), (cx + half, cy + half), (cx + half, cy - half), (cx - half, cy - half)]
poly = {"type": "Polygon", "coordinates": [[*outline, outline[0]]]}

# Independent calculation on the DSM's own 5 cm grid: cell centres inside the outline, DTM sampled nearest onto that grid.
with rasterio.open(dsm_path) as d, rasterio.open(dtm_path) as t:
    dsm = d.read(1, masked=True).astype(float)
    with WarpedVRT(t, crs=d.crs, transform=d.transform, width=d.width, height=d.height, resampling=Resampling.nearest) as view:
        dtm = view.read(1, masked=True).astype(float)
    inside = ~geometry_mask([poly], out_shape=d.shape, transform=d.transform, invert=False)  # True inside
    valid = inside & ~dsm.mask & ~dtm.mask
    cell_area = abs(d.transform.a * d.transform.e)
    diff = (dsm - dtm).filled(np.nan)
    ok = valid & np.isfinite(diff)
    dz = diff[ok]
    indep = {
        "cells": int(ok.sum()), "areaM2": float(ok.sum() * cell_area),
        "missingShare": float(1 - ok.sum() / inside.sum()),
        "fillM3": float(np.clip(dz, 0, None).sum() * cell_area),
        "cutM3": float(np.clip(-dz, 0, None).sum() * cell_area),
    }
    indep["netM3"] = indep["fillM3"] - indep["cutM3"]
    dz_tol = np.where(np.abs(dz) < 0.05, 0.0, dz)
    indep["tolerance5cmFillM3"] = float(np.clip(dz_tol, 0, None).sum() * cell_area)
    indep["tolerance5cmCutM3"] = float(np.clip(-dz_tol, 0, None).sum() * cell_area)
    plane_level = float(np.median(dtm[inside & ~dtm.mask].filled(np.nan)[np.isfinite(dtm[inside & ~dtm.mask].filled(np.nan))]))
    plane_dz = (dsm - plane_level).filled(np.nan)[ok]
    indep["planeLevelM"] = plane_level
    indep["planeFillM3"] = float(np.clip(plane_dz, 0, None).sum() * cell_area)
    indep["planeCutM3"] = float(np.clip(-plane_dz, 0, None).sum() * cell_area)

# posEye's own code path, through the same functions the service calls.
points = outline
app_stock = annotations.volume(WORK, crs, points, "dsm", "dtm")
app_plane = annotations.volume(WORK, crs, points, "dsm", plane_level)

# Height noise on flat ground: the DSM's 5 cm cells against their own 1 m averages, over the 60 m square.
noise = {}
with rasterio.open(dsm_path) as d:
    z = d.read(1, masked=True).astype(float).filled(np.nan)
    rows, cols = np.where(inside & np.isfinite(z))
    r0, r1, c0, c1 = rows.min(), rows.max(), cols.min(), cols.max()
    patch = z[r0:r1 + 1, c0:c1 + 1]
    n = 20  # 20 cells = 1 m
    h, w = (patch.shape[0] // n) * n, (patch.shape[1] // n) * n
    blocks = patch[:h, :w].reshape(h // n, n, w // n, n)
    means = np.nanmean(blocks, axis=(1, 3))
    resid = (blocks - means[:, None, :, None]).reshape(h, w)
    noise = {"residualStdM": float(np.nanstd(resid)), "residualP95AbsM": float(np.nanpercentile(np.abs(resid), 95))}

print(json.dumps({"independent": indep, "app_stockpile_vs_dtm": app_stock, "app_plane": app_plane, "noise": noise, "outline": outline}, indent=1, default=float))
