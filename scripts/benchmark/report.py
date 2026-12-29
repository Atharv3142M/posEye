"""Readable benchmark report from poseye.benchmark-run records (result.json files).

    python report.py <folder with result.json files> [--out report.md]

Lists every run, failures included, then one line per preset: runs, outcomes, median engine time
and peak memory. A run that failed is reported as failed, never left out. Each row names the repository
commit and the input's SHA-256 prefix, so the report can be traced back to the code and the footage.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import result_schema  # noqa: E402


def load(folder: Path) -> list[tuple[str, dict]]:
    runs = []
    for path in sorted(folder.rglob("result.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        if rec.get("schema") != result_schema.SCHEMA:
            continue  # older results from before the schema are not mixed in
        problems = result_schema.validate(rec)
        runs.append((str(path.parent.relative_to(folder)) or path.parent.name, rec | {"_problems": problems}))
    return runs


def _gis(rec: dict) -> str:
    gis = rec.get("gis", {}).get("orthophoto")
    if not gis:
        return "none"
    return "valid" if gis.get("valid") else "FAIL"


def _gps(rec: dict) -> str:
    g = rec.get("gps")
    return f"{g['maxM']:.1f} m" if g else "n/a"


def render(runs: list[tuple[str, dict]]) -> str:
    lines = ["# Benchmark report", "",
             f"{len(runs)} run record(s) with schema {result_schema.SCHEMA} v{result_schema.VERSION}.", ""]
    if not runs:
        lines.append("No records found.")
        return "\n".join(lines) + "\n"
    lines += ["## Runs", "",
              "| Run | Preset | Outcome | Kept | Engine s | Peak GB | Furthest from GPS | Orthophoto | Commit | Input SHA-256 |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, r in runs:
        outcome = r.get("outcome", "?") + (" (invalid record)" if r["_problems"] else "")
        peak = f"{r['enginePeakGB']:.2f}" if "enginePeakGB" in r else "n/a"
        lines.append(f"| {name} | {r.get('preset', '?')} | {outcome} | {r.get('kept', '?')} | "
                     f"{r.get('engineSeconds', '?')} | {peak} | {_gps(r)} | {_gis(r)} | "
                     f"{r.get('repoSha', '?')[:8]} | {str(r.get('videoSha256', '?'))[:12]} |")
    lines += ["", "## By preset", "", "| Preset | Runs | ok | engine-failed | no-output | Median engine s | Median peak GB |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    by = {}
    for _, r in runs:
        by.setdefault(r.get("preset", "?"), []).append(r)
    for preset in sorted(by):
        rs = by[preset]
        count = {k: sum(1 for r in rs if r.get("outcome") == k) for k in result_schema.OUTCOMES}
        secs = [r["engineSeconds"] for r in rs if r.get("outcome") == "ok" and "engineSeconds" in r]
        peaks = [r["enginePeakGB"] for r in rs if "enginePeakGB" in r]
        med_s = f"{statistics.median(secs):.0f}" if secs else "n/a"
        med_p = f"{statistics.median(peaks):.2f}" if peaks else "n/a"
        lines.append(f"| {preset} | {len(rs)} | {count['ok']} | {count['engine-failed']} | {count['no-output']} | {med_s} | {med_p} |")
    lines += ["", "Times are for runs on the same machine only. The engine is not repeatable across runs of the same input, so repeat a setting before you believe a difference."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    text = render(load(a.folder))
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
