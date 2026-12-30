#!/usr/bin/env python3
"""Replace only the "## FFmpeg source" section of the posEye v1.0.0 release notes.

Used by .github/workflows/release-notes-ffmpeg.yml (started by hand).
It changes nothing else: the title, tag, assets, flags and the other sections stay as they are.

Safety rules:
- Only the tag v1.0.0 is accepted.
- The release body must contain exactly one line "## FFmpeg source".
  The section runs to the next line starting with "## " or to the end.
- Only the "body" field is sent, in one PATCH, and only with --apply.
- With no change needed, nothing is sent.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

ALLOWED_TAG = "v1.0.0"
HEADING = "## FFmpeg source"


def replace_section(body: str, new_section: str) -> str:
    """Return body with its single FFmpeg source section replaced. Raises ValueError otherwise."""
    lines = body.split("\n")
    starts = [i for i, line in enumerate(lines) if line.rstrip() == HEADING]
    if len(starts) != 1:
        raise ValueError(f"expected exactly one '{HEADING}' heading, found {len(starts)}")
    start = starts[0]
    end = len(lines)
    for j in range(start + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    new = new_section.strip("\n")
    head = "\n".join(lines[:start])
    tail = "\n".join(lines[end:])
    out = head + ("\n" if head else "") + new + "\n"
    if tail:
        out += "\n" + tail
    return out


class Api:
    def __init__(self, base: str, token: str, repo: str):
        self.base = base.rstrip("/")
        self.token = token
        self.repo = repo

    def _req(self, method: str, path: str, payload: dict | None = None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(f"{self.base}{path}", data=data, method=method)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode() or "null")
        except urllib.error.HTTPError as err:
            raise SystemExit(f"{method} {path} failed: HTTP {err.code}") from err

    def get_release(self, tag: str) -> dict:
        return self._req("GET", f"/repos/{self.repo}/releases/tags/{tag}")

    def patch_body(self, release_id: int, body: str) -> dict:
        return self._req("PATCH", f"/repos/{self.repo}/releases/{release_id}", {"body": body})


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--api", default=os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    p.add_argument("--repo", default=os.environ.get("REPO", "Atharv3142M/posEye"))
    p.add_argument("--tag", default=ALLOWED_TAG)
    p.add_argument("--section-file", required=True)
    p.add_argument("--apply", action="store_true", help="send the change; without it, only report")
    args = p.parse_args(argv)

    if args.tag != ALLOWED_TAG:
        print(f"Refusing tag {args.tag!r}: only {ALLOWED_TAG} is allowed.", file=sys.stderr)
        return 2
    token = os.environ.get("GH_TOKEN", "")
    if not token:
        print("GH_TOKEN is not set.", file=sys.stderr)
        return 2
    with open(args.section_file, encoding="utf-8") as fh:
        section = fh.read()
    if section.strip().split("\n")[0].rstrip() != HEADING:
        print(f"The section file must start with '{HEADING}'.", file=sys.stderr)
        return 2

    api = Api(args.api, token, args.repo)
    rel = api.get_release(args.tag)
    if rel.get("draft"):
        print("The release is a draft. Stop.", file=sys.stderr)
        return 1
    old = rel.get("body") or ""
    try:
        new = replace_section(old, section)
    except ValueError as err:
        print(f"Stop: {err}", file=sys.stderr)
        return 1
    if new == old:
        print(f"{args.tag}: the FFmpeg source section already matches. Nothing to change.")
        return 0
    print(f"{args.tag}: the FFmpeg source section will change. Other text is unchanged.")
    if not args.apply:
        print("Dry run: nothing was sent. Start the workflow with dry_run unchecked to apply.")
        return 0
    api.patch_body(rel["id"], new)
    print(f"{args.tag}: the FFmpeg source section was updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
