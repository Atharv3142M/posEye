#!/usr/bin/env python3
"""Make a short, decodable cut of the Phantom 4 RTK clip without downloading all of it.

The MOV index (moov) sits at the end of the 3.2 GB file, and the first minutes hold
the samples we need. This fetches the first HEAD_BYTES and the last TAIL_BYTES with
HTTP range requests, joins them, and fixes the mdat size so the parser reaches the
moov. Samples in the first part keep their absolute offsets, so a cut from the start
decodes. Then ffmpeg cuts CUT_SECONDS with stream copy.

Usage: make-phantom-cut.py <ffmpeg> <out.mp4> [cut_seconds]
Source: zenodo.org/records/23249633 (CC BY 4.0).
"""
import struct
import subprocess
import sys
import urllib.request

URL = "https://zenodo.org/records/23249633/files/video_srt_telemetry.mov?download=1"
SIZE = 3176989489
HEAD_BYTES = 629145600  # 600 MiB covers the first minute of footage
TAIL_BYTES = 100000     # the index is in the last 69 KB
MAX_CUT = 10


def fetch(start, end):
    req = urllib.request.Request(URL, headers={"Range": f"bytes={start}-{end}"})
    with urllib.request.urlopen(req, timeout=900) as r:
        data = r.read()
    if len(data) != end - start + 1:
        raise SystemExit(f"short range read: wanted {end - start + 1}, got {len(data)}")
    return data


def main():
    ffmpeg, out = sys.argv[1], sys.argv[2]
    cut = min(float(sys.argv[3]) if len(sys.argv) > 3 else 5, MAX_CUT)
    head = bytearray(fetch(0, HEAD_BYTES - 1))
    tail = fetch(SIZE - TAIL_BYTES, SIZE - 1)

    # Find the top-level mdat in the head and point its size at the moov in the tail.
    pos = 0
    mdat_pos = None
    while pos + 8 <= len(head):
        size, kind = struct.unpack(">I4s", head[pos:pos + 8])
        if size == 1:
            raise SystemExit("64-bit atom sizes are not handled")
        if kind == b"mdat":
            mdat_pos = pos
            break
        if size < 8:
            break
        pos += size
    if mdat_pos is None:
        raise SystemExit("no mdat atom in the head")

    moov_rel = tail.find(b"moov")
    if moov_rel < 4:
        raise SystemExit("moov atom not found in the tail")
    moov_abs = len(head) + moov_rel - 4
    struct.pack_into(">I", head, mdat_pos, moov_abs - mdat_pos)

    joined = "phantom_part.mov"
    with open(joined, "wb") as f:
        f.write(bytes(head))
        f.write(tail)

    subprocess.run(
        [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", joined,
         "-map", "0:v:0", "-t", str(cut), "-c", "copy", out],
        check=True,
    )
    print(f"wrote {out} ({cut} s)")


if __name__ == "__main__":
    main()
