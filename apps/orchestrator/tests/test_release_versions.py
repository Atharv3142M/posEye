"""Every file the release procedure names must carry the same version as apps/desktop/package.json."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_release_version_strings_agree():
    version = json.loads((ROOT / "apps/desktop/package.json").read_text(encoding="utf-8"))["version"]
    lock = json.loads((ROOT / "apps/desktop/package-lock.json").read_text(encoding="utf-8"))
    four = version.split("-")[0] + ".0"  # Windows version fields are numeric
    pep440 = version.replace("-rc.", "rc").replace("-beta.", "b")
    found = {
        "package-lock.json": lock["version"],
        "package-lock.json packages['']": lock["packages"][""]["version"],
        "orchestrator pyproject": re.search(r'^version = "([^"]+)"', (ROOT / "apps/orchestrator/pyproject.toml").read_text(), re.M)[1],
        "ORCHESTRATOR_VERSION": re.search(r'^ORCHESTRATOR_VERSION = "([^"]+)"', (ROOT / "apps/orchestrator/src/orchestrator/main.py").read_text(encoding="utf-8"), re.M)[1],
        "posEye.iss": re.search(r'#define MyAppVersion "([^"]+)"', (ROOT / "installer/posEye.iss").read_text(encoding="utf-8"))[1],
    }
    info = (ROOT / "scripts/version_info.txt").read_text(encoding="utf-8")
    found["version_info FileVersion"] = re.search(r"'FileVersion', '([^']+)'", info)[1]
    found["version_info ProductVersion"] = re.search(r"'ProductVersion', '([^']+)'", info)[1]
    found["version_info filevers"] = ".".join(re.search(r"filevers=\(([^)]+)\)", info)[1].replace(" ", "").split(","))
    expected = dict.fromkeys(found, version) | {"version_info FileVersion": four, "version_info filevers": four, "orchestrator pyproject": pep440}
    assert found == expected
