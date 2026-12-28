# Repeat-build check

Checked 2026-12-28 in the cloud container (Linux). The Windows installer cannot be built here (NSIS and
Authenticode are Windows-only), so this check covers the inputs and tooling, not the final installer bytes.

## What was compared

| Check | Method | Result |
|---|---|---|
| Hash-pinned Python wheels | `pip download --require-hashes` of `scripts/requirements-windows.lock` for win_amd64 / cp312, twice into empty folders | 58 wheels, same file names and SHA-256 in both runs. pip also verified each wheel against the lock hash. |
| Python SBOM | `scripts/make_python_sbom.py` run twice on the same lock | Byte-identical CycloneDX output, 58 components. |
| Desktop dependency tree | `apps/desktop/package-lock.json` is committed; `npm ci` installs exactly its `integrity` hashes | Lock-pinned. A full second `npm ci` was not repeated here. |

## What this shows

- The Python inputs are fixed to exact bytes: two resolutions of the lock give the same wheels, and a changed
  wheel fails the hash check.
- The SBOM generator is deterministic.

## What is not yet shown

- **The installer itself is not reproducible yet.** Nothing has compared two Windows builds of the same
  commit byte for byte. Likely sources of drift: the build timestamp in the PE headers and NSIS metadata,
  the Electron/electron-builder download, and the PyInstaller output, which embeds build paths and time.
  To close this, build the same tag twice on clean Windows runners and compare the `.exe` hashes, with
  `SOURCE_DATE_EPOCH` set to the commit time.
- The FFmpeg binary is pinned by SHA-256 in CI, so its bytes are fixed once downloaded, but the build
  configuration is not recorded in this repository yet (see `Docs/LICENSE_INVENTORY.md`).
- The engine image is pinned by digest (see `Docs/PINNED_INPUTS.md`), so its bytes are fixed on pull.

Next step: add a CI job that builds the installer twice from one commit and compares SHA-256 of the output.
