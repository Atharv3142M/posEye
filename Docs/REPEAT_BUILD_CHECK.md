# Repeat-build check

Checked 2026-12-28 in the cloud container (Linux). The Windows installer cannot be built here (NSIS and
Authenticode are Windows-only), so this check covers the inputs and tooling, not the final installer bytes.

## What was compared

| Check | Method | Result |
|---|---|---|
| Hash-pinned Python wheels | `pip download --require-hashes` of `scripts/requirements-windows.lock` for win_amd64 / cp312, twice into empty folders | 58 wheels, same file names and SHA-256 in both runs. pip also verified each wheel against the lock hash. |
| Python SBOM | `scripts/make_python_sbom.py` run twice on the same lock | Byte-identical CycloneDX output, 58 components. |
| Desktop dependency tree | `apps/desktop/package-lock.json` is committed; `npm ci` installs exactly its `integrity` hashes | Lock-pinned. A full second `npm ci` was not repeated here. |

## CI result (PR 76, desktop job)

The desktop job built the installer, then built it again from the same commit and compared SHA-256 hashes:

- first:  `F16C76797E06617DD9F37D3DE89AA48E0DB148B988FE3A7D790C1CEFDC28B656`
- second: `F44D9AAA8F257E3C9920813826662524FA1216F1965E98C3C2AACF826E3E545C`

**The two installers differ, so the build is not reproducible yet.** The cause has not been investigated. Candidates are the build timestamp in the PE and NSIS metadata, and PyInstaller output that embeds build paths or times. The comparison step reports only; the job passed.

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

Next steps: find which bytes differ (unpack both installers and diff their contents), then fix the drift, for example by setting `SOURCE_DATE_EPOCH` and fixing the PyInstaller output path. Once two builds match, make the comparison step fail the job.
