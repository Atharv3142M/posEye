# Repeat-build check

Last updated 2026-12-29. The Windows installer is built twice from one commit on GitHub's Windows runners
(main and release tags only, in the desktop job). The job compares the two builds and writes the result to
`sbom/`; it reports and never fails. The comparison tool is `scripts/compare_builds.py`.

## Result

**The installer is not byte-identical between two builds of one commit. The unpacked app is.**

| Layer | Result (run 52598581471, commit 5025a46) |
|---|---|
| PE header timestamp of the installer | Same. Electron-builder sets a fixed value. |
| Unpacked app files (`win-unpacked`, 86 files) | Same bytes in every file. `posEye.exe` differs only in its modification time. |
| Files inside the NSIS payload | Same bytes in every file. Differences are modification times only. |
| Installer file | Differs in about 242 MB of 243 MB, as one range. Compressed data shifts after the first stored time that differs. |

The installer stores each file's modification time, and the compressed stream then varies everywhere.
Byte-identical output therefore depends on every stored time, not on the content.

## Causes and what was done

1. **Modification times of the packed app files (fixed).** Build time was stored in every file. `apps/desktop/scripts/normalize-timestamps.cjs`
   is an electron-builder `afterPack` hook that sets every file and folder to `SOURCE_DATE_EPOCH`, or the commit time
   when it is unset. The unpacked file bytes were already identical before this change.
2. **`posEye.exe` modification time (not fixed).** electron-builder edits the executable (icon, version resource) after
   the `afterPack` hook, so its time is reset. The hook runs before that step, and `afterSign` does not run
   for an unsigned build, so no hook in this configuration can set it.
3. **NSIS plugin files and the uninstaller (not fixed).** `$PLUGINSDIR` plugin DLLs and the generated
   `Uninstall posEye.exe` carry the time of their build-time copy, set by electron-builder and makensis. Their bytes match.
   Fixing this needs electron-builder or NSIS to honour `SOURCE_DATE_EPOCH`, or a patch to them.
4. **Application archive `app-64.7z` (follows from 1 and 2).** Its bytes are the same in both runs. Its stored modification
   time changes with the time of creation.

PE header timestamps, the PyInstaller output and the Python wheels were already the same in both builds.

## Acceptance rule (v1.1)

Accepted for the stable v1.1 (recommended by the coordinator, accepted by Atharv on 2026-12-30):

- **Required:** every unpacked app file must match byte for byte between two builds of one commit. The main-branch
  build fails if one does not, or if it finds no files to compare.
- **Not required:** identical installer bytes. The installer differences below are documented, and they do not fail the job.

Known installer differences (not fixed, with their causes):

- `posEye.exe` modification time: electron-builder edits the executable after the `afterPack` hook and resets its time.
- NSIS plugin files and `Uninstall posEye.exe`: NSIS stores the build time of their copies. Their bytes match.
- `app-64.7z` modification time: follows from the two above. Its contents are the same.
- The installer as a whole therefore differs in its compressed stream.

Byte-identical installers would need electron-builder or NSIS to honour `SOURCE_DATE_EPOCH`, or a patch to them. Not planned.

## Reports in each main build

- `sbom/repeat-build.txt`: IDENTICAL or DIFFERENT, with the two SHA-256 values.
- `sbom/repeat-build-diff.txt`: unpacked files that differ.
- `sbom/installer-diff.txt`: sizes, PE timestamps, and the differing byte ranges by PE section.
- `sbom/unpacked-tree-diff.txt`: the unpacked app, byte and time per file.
- `sbom/nsis-payload-diff.txt` and `sbom/app-archive-diff.txt`: the files inside the installer.

## Other inputs

- Python wheels: hash-pinned in `scripts/requirements-windows.lock`. Two resolutions give the same wheels, and a changed wheel fails the hash check.
- SBOM: `scripts/make_python_sbom.py` produces identical output from the same lock.
- FFmpeg: its build is recorded and pinned by SHA-256 in CI (`Docs/LICENSE_INVENTORY.md`).
- Engine image: pinned by digest (`Docs/PINNED_INPUTS.md`).
