"""Write a CycloneDX 1.5 SBOM for the hash-pinned Windows Python lock.

Reads the output of `uv pip compile --generate-hashes` (name==version lines,
each followed by sha256 hash lines) and records every pinned package with its
purl and SHA-256 hashes. Uses only the standard library, so CI needs no extra
tool to be installed.

Usage: python scripts/make_python_sbom.py <lock> <output.json>
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from pathlib import Path

PIN = re.compile(r"^([A-Za-z0-9_.\-]+)==([^\s\\]+)")
HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})")


def parse_lock(text: str) -> list[dict]:
    components: dict[tuple[str, str], dict] = {}
    current: tuple[str, str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pin = PIN.match(line)
        if pin:
            name, version = pin.group(1).lower(), pin.group(2)
            current = (name, version)
            components.setdefault(current, {"name": name, "version": version, "hashes": []})
        if current is not None:
            for digest in HASH.findall(line):
                if digest not in components[current]["hashes"]:
                    components[current]["hashes"].append(digest)
    return [components[key] for key in sorted(components)]


def to_cyclonedx(components: list[dict]) -> dict:
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'posEye-python-' + str(len(components)))}",
        "version": 1,
        "metadata": {"component": {"type": "application", "name": "posEye-python-backend"}},
        "components": [
            {
                "type": "library",
                "name": c["name"],
                "version": c["version"],
                "purl": f"pkg:pypi/{c['name']}@{c['version']}",
                "hashes": [{"alg": "SHA-256", "content": h} for h in c["hashes"]],
            }
            for c in components
        ],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    components = parse_lock(Path(argv[1]).read_text(encoding="utf-8"))
    if not components:
        print("no pinned packages found in lock", file=sys.stderr)
        return 1
    Path(argv[2]).write_text(json.dumps(to_cyclonedx(components), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(components)} components")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
