#!/usr/bin/env python3
"""Compare two builds of the same Windows installer, or two unpacked trees, and report where they differ.

  compare_builds.py installer A.exe B.exe REPORT.txt
      Reports size, SHA-256, the PE header timestamp, and the byte ranges that differ, labelled by PE
      section. Data after the last section (the overlay) is where NSIS keeps its payload.
  compare_builds.py tree DIR_A DIR_B REPORT.txt
      Reports, per file, whether the bytes and the modification time match (times in UTC, seconds).

Writes the report to REPORT.txt and prints the first lines. Exit code is 0 even when the builds differ:
this is a report, not a gate.
"""
import datetime
import hashlib
import os
import struct
import sys

CHUNK = 64 * 1024


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def pe_layout(path):
    """Return (timestamp, [(name, start, end)]) for a PE file; empty sections list if not a PE."""
    with open(path, "rb") as handle:
        head = handle.read(64 * 1024)
    if head[:2] != b"MZ":
        return None, []
    lfanew = struct.unpack_from("<I", head, 0x3C)[0]
    if head[lfanew:lfanew + 4] != b"PE\0\0":
        return None, []
    timestamp = struct.unpack_from("<I", head, lfanew + 8)[0]
    count = struct.unpack_from("<H", head, lfanew + 6)[0]
    opt_size = struct.unpack_from("<H", head, lfanew + 20)[0]
    table = lfanew + 24 + opt_size
    sections = []
    for index in range(count):
        base = table + index * 40
        name = head[base:base + 8].rstrip(b"\0").decode("ascii", "replace")
        raw_size, raw_ptr = struct.unpack_from("<II", head, base + 16)
        sections.append((name, raw_ptr, raw_ptr + raw_size))
    return timestamp, sections


def section_of(offset, sections, file_size):
    for name, start, end in sections:
        if start <= offset < end:
            return name
    last_end = max((end for _, _, end in sections), default=0)
    return "overlay (after last section)" if offset >= last_end else "header"


def compare_installers(first, second, out):
    lines = []
    size_a, size_b = os.path.getsize(first), os.path.getsize(second)
    lines.append(f"A: {os.path.basename(first)} size={size_a} sha256={sha256_file(first)}")
    lines.append(f"B: {os.path.basename(second)} size={size_b} sha256={sha256_file(second)}")
    ts_a, sections = pe_layout(first)
    ts_b, _ = pe_layout(second)
    if ts_a is not None:
        fmt = lambda t: f"{t} ({datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat()})"
        lines.append(f"PE TimeDateStamp A: {fmt(ts_a)}")
        lines.append(f"PE TimeDateStamp B: {fmt(ts_b)}")
    lines.append("PE sections: " + ", ".join(f"{n} [{s}-{e})" for n, s, e in sections))

    differing_chunks = []
    total_bytes = 0
    compared = min(size_a, size_b)
    with open(first, "rb") as fa, open(second, "rb") as fb:
        offset = 0
        while offset < compared:
            a = fa.read(CHUNK)
            b = fb.read(CHUNK)
            if a != b:
                differing_chunks.append(offset)
                total_bytes += sum(1 for x, y in zip(a, b) if x != y)
            offset += len(a)
            if not a:
                break
    lines.append(f"Compared bytes: {compared}; differing bytes: {total_bytes}; differing 64 KiB chunks: {len(differing_chunks)}")
    if size_a != size_b:
        lines.append(f"Size differs by {size_b - size_a} bytes (B minus A)")

    ranges = []
    for start in differing_chunks:
        end = min(start + CHUNK, compared)
        if ranges and start == ranges[-1][1]:
            ranges[-1][1] = end
        else:
            ranges.append([start, end])
    lines.append(f"Differing ranges: {len(ranges)}")
    for start, end in ranges[:200]:
        lines.append(f"  [{start}-{end}) {end - start} bytes  section: {section_of(start, sections, size_a)}")
    if len(ranges) > 200:
        lines.append(f"  ... {len(ranges) - 200} more ranges")
    with open(out, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))


def walk(root):
    found = {}
    for folder, _, files in os.walk(root):
        for name in files:
            full = os.path.join(folder, name)
            rel = os.path.relpath(full, root).replace("\\", "/")
            found[rel] = full
    return found


def compare_trees(dir_a, dir_b, out):
    files_a, files_b = walk(dir_a), walk(dir_b)
    lines = [f"Files in A: {len(files_a)}, in B: {len(files_b)}"]
    same = differ = 0
    for rel in sorted(set(files_a) | set(files_b)):
        if rel not in files_a:
            lines.append(f"only in B: {rel}")
            differ += 1
        elif rel not in files_b:
            lines.append(f"only in A: {rel}")
            differ += 1
        else:
            pa, pb = files_a[rel], files_b[rel]
            ma, mb = int(os.path.getmtime(pa)), int(os.path.getmtime(pb))
            ha, hb = sha256_file(pa), sha256_file(pb)
            if ha == hb and ma == mb:
                same += 1
                continue
            differ += 1
            parts = []
            if ha != hb:
                parts.append("bytes")
            if ma != mb:
                parts.append(f"mtime {ma} vs {mb}")
            lines.append(f"differs ({'; '.join(parts)}): {rel}")
    lines.append(f"Identical files (bytes and mtime): {same}; differing or one-sided: {differ}")
    with open(out, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] not in ("installer", "tree"):
        sys.exit(__doc__)
    mode, a, b, report = sys.argv[1:]
    if mode == "installer":
        compare_installers(a, b, report)
    else:
        compare_trees(a, b, report)
