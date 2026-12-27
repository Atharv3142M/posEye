"""Progressive viewer data: the project's LAZ cloud as a COPC octree (copclib, BSD).

Each point is stored once. A node keeps at most NODE_CAP points and passes the rest to its children, so coarse
levels hold a random sample of the whole cloud and deep levels hold the rest.
"""

from __future__ import annotations

import os
import struct
import threading
from pathlib import Path

import numpy as np

# shortcut: octree depth fixed at 8 (256 cells a side at the finest level), upgrade if flights cover more than ~10 km a side at 5 cm.
MAX_DEPTH = 8
# shortcut: node cap is fixed at 50k points, so a node's binary is about 1 MB, upgrade when the viewer needs smaller requests.
NODE_CAP = 50_000
POINT_FORMAT = 7  # COPC needs format 6 to 8; 7 carries RGB
COPC_FILE = "cloud.copc.laz"
_build_lock = threading.Lock()


def _read_points(laz: Path, offset: list[float] | None) -> tuple[np.ndarray, np.ndarray]:
    import laspy

    xyz_parts, rgb_parts = [], []
    with laspy.open(laz) as reader:
        for chunk in reader.chunk_iterator(1_000_000):
            x, y = np.asarray(chunk.x), np.asarray(chunk.y)
            if offset:
                x, y = x - offset[0], y - offset[1]
            xyz_parts.append(np.column_stack((x, y, np.asarray(chunk.z))))
            rgb_parts.append(np.column_stack((np.asarray(chunk.red), np.asarray(chunk.green), np.asarray(chunk.blue))))
    return np.vstack(xyz_parts), np.vstack(rgb_parts).astype(np.uint16)


def build_copc(laz: Path, offset: list[float] | None, out: Path, cap: int = NODE_CAP) -> Path:
    """Write the octree COPC file next to the LAZ's frame (offset subtracted, as in the mesh)."""
    import copclib as c

    xyz, rgb = _read_points(laz, offset)
    if rgb.size and rgb.max() <= 255:
        rgb = rgb * np.uint16(257)  # the engine writes 8-bit colours; COPC stores 16-bit, so 255 becomes 65535
    lo, hi = xyz.min(axis=0), xyz.max(axis=0)
    center = (lo + hi) / 2
    half = float((hi - lo).max()) / 2 + 1e-3
    origin = center - half

    rng = np.random.default_rng(0)
    order = rng.permutation(len(xyz))
    xyz, rgb = xyz[order], rgb[order]
    remaining = np.arange(len(xyz))

    config = c.CopcConfigWriter(POINT_FORMAT, c.Vector3(0.001, 0.001, 0.001), c.Vector3(*map(float, np.round(center, 3))), "")  # offset at the centre (on the 1 mm grid) keeps large coordinates inside int32
    info = config.copc_info
    info.center_x, info.center_y, info.center_z = map(float, center)
    info.halfsize = half
    info.spacing = 2 * half / 2**MAX_DEPTH
    writer = c.FileWriter(str(out), config)

    for depth in range(MAX_DEPTH + 1):
        if remaining.size == 0:
            break
        cells = 2**depth
        size = 2 * half / cells
        cell = np.clip(np.floor((xyz[remaining] - origin) / size).astype(np.int64), 0, cells - 1)
        flat = (cell[:, 0] * cells + cell[:, 1]) * cells + cell[:, 2]
        by_cell = np.argsort(flat, kind="stable")  # stable: keeps the shuffled order inside each cell
        sorted_flat = flat[by_cell]
        starts = np.r_[0, np.flatnonzero(np.diff(sorted_flat)) + 1]
        rank = np.arange(len(sorted_flat)) - np.repeat(starts, np.diff(np.r_[starts, len(sorted_flat)]))
        keep = np.ones(len(sorted_flat), dtype=bool) if depth == MAX_DEPTH else rank < cap
        for group_start, group_end in zip(starts, np.r_[starts[1:], len(sorted_flat)]):
            sel = by_cell[group_start:group_end][keep[group_start:group_end]]
            if sel.size == 0:
                continue
            i = cell[sel[0]]
            points = c.Points(POINT_FORMAT)
            for k in sel:
                g = remaining[k]
                p = points.CreatePoint()
                p.x, p.y, p.z = map(float, xyz[g])
                p.red, p.green, p.blue = map(int, rgb[g])
                p.intensity = 0
                points.AddPoint(p)
            writer.AddNode(c.VoxelKey(depth, int(i[0]), int(i[1]), int(i[2])), points)
        taken = np.zeros(remaining.size, dtype=bool)
        taken[by_cell[keep]] = True
        remaining = remaining[~taken]
    writer.Close()
    return out


def hierarchy(copc: Path) -> dict:
    """Every node's key and point count, and the root cube, for the viewer to decide what to load."""
    import copclib as c

    reader = c.FileReader(str(copc))
    info = reader.copc_config.copc_info
    nodes = [[n.key.d, n.key.x, n.key.y, n.key.z, n.point_count] for n in reader.GetAllNodes() if n.point_count > 0]
    reader.Close()
    return {
        "center": [info.center_x, info.center_y, info.center_z],
        "halfsize": info.halfsize,
        "nodes": nodes,
    }


def reader_center(copc: Path) -> np.ndarray:
    import copclib as c

    reader = c.FileReader(str(copc))
    info = reader.copc_config.copc_info
    center = np.array([info.center_x, info.center_y, info.center_z])
    reader.Close()
    return center


def node_bytes(copc: Path, key: tuple[int, int, int, int]) -> bytes | None:
    """One node as binary: uint32 count, float32 x y z per point relative to the cloud centre, then uint16 r g b per point."""
    import copclib as c

    reader = c.FileReader(str(copc))
    try:
        points = reader.GetPoints(c.VoxelKey(*key))
    except RuntimeError:
        return None
    finally:
        reader.Close()
    n = len(points.x)
    if n == 0:
        return None
    info = reader_center(copc)
    xyz = (np.column_stack((np.asarray(points.x), np.asarray(points.y), np.asarray(points.z))) - info).astype("<f4")
    rgb = np.column_stack((np.asarray(points.red), np.asarray(points.green), np.asarray(points.blue))).astype("<u2")
    return struct.pack("<I", n) + xyz.tobytes() + rgb.tobytes()


def copc_file(work_dir: Path, odm: Path) -> Path | None:
    """The job's COPC file, built from its LAZ on first use. None when the job has no LAZ."""
    from orchestrator.geomap import _model_offset
    from orchestrator.jobs import point_cloud_file

    laz = point_cloud_file(odm) if odm.is_dir() else None
    if laz is None:
        return None
    out = work_dir / COPC_FILE
    with _build_lock:
        if not out.is_file():
            tmp = work_dir / "cloud.tmp.copc.laz"
            build_copc(laz, _model_offset(work_dir), tmp)
            os.replace(tmp, out)
    return out
