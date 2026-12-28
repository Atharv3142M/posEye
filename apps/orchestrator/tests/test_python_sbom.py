"""The Python SBOM must list every pinned package, each with its hashes."""

import importlib.util
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
LOCK = REPO / "scripts" / "requirements-windows.lock"


def _load():
    spec = importlib.util.spec_from_file_location("make_python_sbom", REPO / "scripts" / "make_python_sbom.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_lock_pin_is_in_the_sbom(tmp_path):
    mod = _load()
    out = tmp_path / "sbom.json"
    assert mod.main(["make_python_sbom.py", str(LOCK), str(out)]) == 0
    bom = json.loads(out.read_text(encoding="utf-8"))
    assert bom["bomFormat"] == "CycloneDX"
    pins = re.findall(r"^([A-Za-z0-9_.\-]+)==([^\s\\]+)", LOCK.read_text(encoding="utf-8"), re.M)
    listed = {(c["name"], c["version"]) for c in bom["components"]}
    assert len(pins) > 50
    for name, version in pins:
        assert (name.lower(), version) in listed, f"{name}=={version} missing from SBOM"


def test_components_carry_sha256_hashes(tmp_path):
    mod = _load()
    out = tmp_path / "sbom.json"
    mod.main(["make_python_sbom.py", str(LOCK), str(out)])
    bom = json.loads(out.read_text(encoding="utf-8"))
    pillow = next(c for c in bom["components"] if c["name"] == "pillow")
    assert pillow["version"] == "13.0.0"
    assert pillow["purl"] == "pkg:pypi/pillow@13.0.0"
    assert pillow["hashes"] and all(h["alg"] == "SHA-256" and len(h["content"]) == 64 for h in pillow["hashes"])
    assert all(c["hashes"] for c in bom["components"]), "a pinned package has no hash"
