import json
from pathlib import Path

import pytest

from orchestrator.preview import cloud_preview


def test_cloud_preview_samples_obj_vertices(tmp_path: Path):
    odm = tmp_path / "odm"
    odm.mkdir()
    (odm / "model.obj").write_text("v 0 0 0\nv 1 2 3\nf 1 1 1\n", encoding="utf-8")
    path = cloud_preview(tmp_path, odm, limit=10)
    assert path is not None
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["count"] == 2
    assert data["positions"] == [0.0, 0.0, 0.0, 1.0, 2.0, 3.0]
    assert cloud_preview(tmp_path, odm, limit=10) == path


def _write_laz(path: Path, xyz: list[tuple[float, float, float]], rgb: list[int]) -> None:
    import laspy
    import numpy as np

    header = laspy.LasHeader(point_format=2, version="1.2")
    header.offsets = np.array([500000.0, 5000000.0, 0.0])
    header.scales = np.array([0.001, 0.001, 0.001])
    las = laspy.LasData(header)
    points = np.array(xyz, dtype=np.float64)
    las.x, las.y, las.z = points[:, 0], points[:, 1], points[:, 2]
    las.red = las.green = las.blue = np.array(rgb, dtype=np.uint16)
    las.write(path)


def test_cloud_preview_reads_laz_in_model_frame(tmp_path: Path):
    odm = tmp_path / "odm"
    (odm / "odm_georeferencing").mkdir(parents=True)
    (odm / "odm_georeferencing" / "coords.txt").write_text("+proj=utm\n500000 5000000\n", encoding="utf-8")
    _write_laz(odm / "odm_georeferenced_model.laz", [(500010.5, 5000020.25, 3.0), (500001.0, 5000002.0, 1.0)], [65535, 0])
    (odm / "model.obj").write_text("v 9 9 9\n", encoding="utf-8")  # the LAZ wins over the mesh

    path = cloud_preview(tmp_path, odm, limit=10)
    assert path is not None and path.name == "cloud_preview_laz.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["count"] == 2 and data["total"] == 2
    assert data["positions"] == pytest.approx([10.5, 20.25, 3.0, 1.0, 2.0, 1.0], abs=1e-3)
    assert data["colors"] == pytest.approx([1.0, 1.0, 1.0, 0.0, 0.0, 0.0])


def test_cloud_preview_laz_respects_limit(tmp_path: Path):
    odm = tmp_path / "odm"
    odm.mkdir()
    _write_laz(odm / "model.laz", [(500000.0 + i, 5000000.0, 0.0) for i in range(50)], [0] * 50)
    data = json.loads(cloud_preview(tmp_path, odm, limit=7).read_text(encoding="utf-8"))
    assert data["count"] == 7 and data["total"] == 50
    assert len(data["positions"]) == 21
