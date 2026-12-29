"""Check and fetch the benchmark datasets listed in datasets.json.

    python datasets.py list
    python datasets.py check <dir>                 # verify files already on disk; no network
    python datasets.py fetch <id> <dir> --yes      # download, then verify each file's MD5 and size

Nothing is downloaded without --yes. Footage is never written into the repository:
keep <dir> outside it. Every file must match the MD5 and size in datasets.json or it is
removed and the command fails.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "datasets.json"
CHUNK = 1 << 20


def load(path: Path = MANIFEST) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    if d.get("schema") != "poseye.benchmark-datasets" or d.get("schemaVersion") != 1:
        raise ValueError(f"{path}: not a poseye.benchmark-datasets v1 manifest")
    return d


def by_id(d: dict, dataset_id: str) -> dict:
    for ds in d["datasets"]:
        if ds["id"] == dataset_id:
            return ds
    raise KeyError(f"no dataset {dataset_id!r}; known: {', '.join(x['id'] for x in d['datasets'])}")


def download_bytes(ds: dict) -> int:
    return sum(f["bytes"] for f in ds["files"])


def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def check_file(path: Path, spec: dict) -> str | None:
    """Return None when the file matches its spec, otherwise a reason."""
    if not path.is_file():
        return "missing"
    size = path.stat().st_size
    if size != spec["bytes"]:
        return f"size {size}, expected {spec['bytes']}"
    if md5_of(path) != spec["md5"]:
        return "MD5 differs"
    return None


def check_dir(ds: dict, root: Path) -> list[tuple[str, str | None]]:
    return [(f["name"], check_file(root / f["name"], f)) for f in ds["files"]]


def fetch(ds: dict, root: Path, opener=urllib.request.urlopen) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for spec in ds["files"]:
        target = root / spec["name"]
        if check_file(target, spec) is None:
            print(f"ok      {spec['name']} already present and verified")
            continue
        print(f"fetch   {spec['name']} ({spec['bytes']:,} bytes)")
        part = target.with_name(target.name + ".part")
        with opener(spec["url"]) as src, part.open("wb") as dst:
            for block in iter(lambda: src.read(CHUNK), b""):
                dst.write(block)
        reason = check_file(part, spec)
        if reason:
            part.unlink(missing_ok=True)
            raise SystemExit(f"{spec['name']}: {reason}; removed the download")
        part.replace(target)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("check")
    c.add_argument("dir", type=Path, help="folder that holds the dataset files")
    c.add_argument("--dataset", help="check one dataset id; default: every dataset whose files are present")
    f = sub.add_parser("fetch")
    f.add_argument("id")
    f.add_argument("dir", type=Path)
    f.add_argument("--yes", action="store_true", help="confirm the download; required")
    a = p.parse_args(argv)

    d = load()
    if a.cmd == "list":
        for ds in d["datasets"]:
            print(f"{ds['id']:<22} {download_bytes(ds) / 2**30:6.2f} GiB  {ds['licence']:<10} truth={ds['truthAvailable']}  {ds['recordUrl']}")
        return 0
    if a.cmd == "check":
        ids = [a.dataset] if a.dataset else [x["id"] for x in d["datasets"]]
        bad = 0
        for dataset_id in ids:
            ds = by_id(d, dataset_id)
            results = check_dir(ds, a.dir)
            if a.dataset is None and all(r == "missing" for _, r in results):
                continue
            for name, reason in results:
                print(f"{dataset_id:<22} {name:<28} {'ok' if reason is None else reason}")
                bad += reason is not None
        return 1 if bad else 0
    if not a.yes:
        print("refusing to download without --yes (footage is large and licensed; see datasets.json)", file=sys.stderr)
        return 2
    fetch(by_id(d, a.id), a.dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
