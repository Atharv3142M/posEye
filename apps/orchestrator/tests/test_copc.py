import struct
from pathlib import Path

import numpy as np
import laspy
import pytest

from orchestrator.copc import build_copc, hierarchy, node_bytes


def _write_laz(path: Path, xyz: np.ndarray, rgb: np.ndarray) -> None:
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = np.array([500000.0, 5000000.0, 0.0])
    header.scales = np.array([0.001, 0.001, 0.001])
    las = laspy.LasData(header)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    las.red, las.green, las.blue = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    las.write(path)


@pytest.fixture
def cloud(tmp_path: Path):
    rng = np.random.default_rng(1)
    n = 3000
    xyz = np.column_stack((500000 + rng.uniform(0, 200, n), 5000000 + rng.uniform(0, 120, n), rng.uniform(0, 40, n)))
    rgb = rng.integers(0, 65535, (n, 3), dtype=np.uint16)
    laz = tmp_path / "model.laz"
    _write_laz(laz, xyz, rgb)
    return laz, xyz, rgb


def test_copc_keeps_every_point_once_and_in_its_node(tmp_path: Path, cloud):
    laz, xyz, rgb = cloud
    out = build_copc(laz, [500000.0, 5000000.0], tmp_path / "cloud.copc.laz", cap=200)
    info = hierarchy(out)
    assert sum(node[4] for node in info["nodes"]) == len(xyz)
    assert len(info["nodes"]) > 1  # the cap forces several levels

    with laspy.open(laz) as reader:
        las = reader.read()
    # compare on the LAZ's own 1 mm grid, the values the reader sees
    original = np.round((np.column_stack((las.x, las.y, las.z)) - [500000.0, 5000000.0, 0.0]) / 0.001).astype(np.int64)
    stored = []
    center, half = np.array(info["center"]), info["halfsize"]
    for d, x, y, z, count in info["nodes"]:
        blob = node_bytes(out, (d, x, y, z))
        assert blob is not None
        n = struct.unpack_from("<I", blob, 0)[0]
        assert n == count
        rel = np.frombuffer(blob, dtype="<f4", count=3 * n, offset=4).reshape(n, 3).astype(np.float64)
        size = 2 * half / 2**d
        lo = -half + np.array([x, y, z]) * size  # node boxes are relative to the centre
        assert np.all(rel >= lo - 1e-3) and np.all(rel <= lo + size + 1e-3)
        pts = rel + center  # back to the model frame
        stored.append(np.round(pts / 0.001).astype(np.int64))
    stored = np.vstack(stored)
    assert len(stored) == len(xyz)
    # every input point comes back once, to within the 1 mm scale
    assert np.array_equal(np.unique(stored, axis=0), np.unique(original, axis=0))


def test_node_bytes_colours_are_16_bit(tmp_path: Path, cloud):
    laz, xyz, rgb = cloud
    out = build_copc(laz, [500000.0, 5000000.0], tmp_path / "cloud.copc.laz", cap=200)
    root = node_bytes(out, (0, 0, 0, 0))
    n = struct.unpack_from("<I", root, 0)[0]
    colours = np.frombuffer(root, dtype="<u2", count=3 * n, offset=4 + 12 * n).reshape(n, 3)
    assert colours.max() > 255
    assert node_bytes(out, (0, 9, 9, 9)) is None  # an empty or absent node


def test_cloud_routes_serve_hierarchy_and_nodes(tmp_path: Path, monkeypatch, cloud):
    from fastapi.testclient import TestClient

    from orchestrator.main import app, store

    token = "copc-route-token"
    monkeypatch.setattr("orchestrator.main.API_TOKEN", token)
    laz, _, _ = cloud
    job = store.create(tmp_path / "flight.mp4")
    odm = job.work_dir / "odm"
    odm.mkdir(parents=True, exist_ok=True)
    (odm / "odm_georeferenced_model.laz").write_bytes(laz.read_bytes())

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(f"/jobs/{job.id}/cloud/hierarchy").status_code == 401

    info = client.get(f"/jobs/{job.id}/cloud/hierarchy", headers=headers).json()
    d, x, y, z, count = info["nodes"][0]
    node = client.get(f"/jobs/{job.id}/cloud/{d}/{x}/{y}/{z}", headers=headers)
    assert node.status_code == 200 and struct.unpack_from("<I", node.content, 0)[0] == count
    assert client.get(f"/jobs/{job.id}/cloud/9/0/0/0", headers=headers).status_code == 404
    assert client.get(f"/jobs/{job.id}/cloud/1/2/0/0", headers=headers).status_code == 404


def test_eight_bit_colours_are_scaled_to_16_bit(tmp_path: Path):
    rng = np.random.default_rng(2)
    n = 300
    xyz = np.column_stack((500000 + rng.uniform(0, 50, n), 5000000 + rng.uniform(0, 50, n), rng.uniform(0, 5, n)))
    rgb8 = rng.integers(0, 256, (n, 3), dtype=np.uint16)
    laz = tmp_path / "model.laz"
    _write_laz(laz, xyz, rgb8)
    out = build_copc(laz, [500000.0, 5000000.0], tmp_path / "cloud.copc.laz", cap=1000)
    blob = node_bytes(out, (0, 0, 0, 0))
    count = struct.unpack_from("<I", blob, 0)[0]
    colours = np.frombuffer(blob, dtype="<u2", count=3 * count, offset=4 + 12 * count).reshape(count, 3)
    assert colours.max() <= 65535 and colours.max() > 255
    assert set(np.unique(colours // 257)) <= set(range(256))  # every colour is an 8-bit value times 257
