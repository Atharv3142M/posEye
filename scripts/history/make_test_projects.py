"""Make three small finished projects of one invented site, to try site history in the app without an engine run.

python make_test_projects.py <jobs folder>

Writes "Test site June" and "Test site September" (a 20 m stockpile, 3 m high, added between them) and "Test site other CRS"
(EPSG:32633, which the comparison must refuse). The heights are synthetic and are not a reconstruction of any real place.
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin

from orchestrator import annotations

LEFT, TOP, CELL = 476000.0, 4046100.0, 0.5
ROWS, COLUMNS = 300, 400  # 150 m by 200 m
PROVENANCE = {"savedBy": "make_test_projects", "project": {"id": "", "name": ""}, "inputs": {}, "outputs": []}


def ground(x, y):
    return 100 + 3 * np.sin(x / 7.0) + 2 * np.cos(y / 5.0) + 0.5 * np.sin(x / 2.3 + y / 3.1)


def project(root: Path, name: str, heights: np.ndarray, crs: CRS, left: float = LEFT) -> Path:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    job_id = name.lower().replace(" ", "-")
    work = root / job_id
    (work / "odm" / "odm_georeferencing").mkdir(parents=True, exist_ok=True)
    (work / "odm" / "odm_georeferencing" / "proj.txt").write_text(crs.to_string(), encoding="utf-8")
    (work / "odm" / "odm_dem").mkdir(parents=True, exist_ok=True)
    with rasterio.open(work / "odm" / "odm_dem" / "dsm.tif", "w", driver="GTiff", height=ROWS, width=COLUMNS, count=1, dtype="float32",
                       crs=crs, transform=from_origin(left, TOP, CELL, CELL), nodata=-9999.0) as dst:
        dst.write(heights.astype("float32"), 1)
    # A plain grey orthophoto over the same square, so that the project has a map to show.
    (work / "odm" / "odm_orthophoto").mkdir(parents=True, exist_ok=True)
    grey = np.clip((heights - 95) / 15 * 255, 0, 255).astype("uint8")
    with rasterio.open(work / "odm" / "odm_orthophoto" / "odm_orthophoto.tif", "w", driver="GTiff", height=ROWS, width=COLUMNS, count=3,
                       dtype="uint8", crs=crs, transform=from_origin(left, TOP, CELL, CELL)) as dst:
        dst.write(np.stack([grey, grey, grey]))
    (work / "job.json").write_text(json.dumps({
        "id": job_id, "name": name, "description": "Synthetic heights for trying site history.", "stage": "ready", "percent": 100,
        "message": "Model ready", "isGeoreferenced": True, "createdAt": now, "updatedAt": now, "completedAt": now,
        "videoPath": "", "preset": "balanced", "frameCount": 0, "geotagged": 0,
    }, indent=1), encoding="utf-8")
    return work


def main(jobs: Path) -> None:
    jobs.mkdir(parents=True, exist_ok=True)
    rows, columns = np.mgrid[:ROWS, :COLUMNS] + 0.5
    x, y = LEFT + columns * CELL, TOP - rows * CELL
    june = ground(x, y)
    september = june.copy()
    september[(np.abs(x - (LEFT + 100)) < 10) & (np.abs(y - (TOP - 75)) < 10)] += 3.0  # the stockpile, 3 m high
    june_work = project(jobs, "Test site June", june, CRS.from_epsg(32652))
    time.sleep(1.1)  # the projects list in creation order
    project(jobs, "Test site September", september, CRS.from_epsg(32652))
    time.sleep(1.1)
    project(jobs, "Test site other CRS", june, CRS.from_epsg(32633))
    # An outline around the stockpile, saved in the earlier project so that its volume shows in the comparison.
    square = [(LEFT + 80, TOP - 55), (LEFT + 120, TOP - 55), (LEFT + 120, TOP - 95), (LEFT + 80, TOP - 95)]
    annotations.add(june_work, CRS.from_epsg(32652), PROVENANCE, "area", square)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
