# License inventory

Checked 2026-12-28 against the hash-pinned Windows lock (`scripts/requirements-windows.lock`, 58 packages),
the desktop lockfile (`apps/desktop/package-lock.json`, 435 entries), and the pinned engine and FFmpeg inputs.
posEye itself is GPLv3 (decided 2026-12-26, see README and LICENSE).

Scope: what the installer ships or runs, and what only the build uses. Licence values come from PyPI
(`license_expression`, with `license` and classifiers as fallback) and from each package's `package.json`.
Values were read from the registry and not from the wheel files themselves, so treat them as a
first-pass inventory to confirm with a tool such as `pip-licenses` or `license-checker` before a
release that needs a legal sign-off.

## Shipped in the installer

### Python (every package in the Windows lock)

PyInstaller freezes only what the orchestrator imports, so the installer may leave some of these out.
The table lists all 58 locked packages, which is the conservative set.

| Package | Version | License |
|---|---|---|
| affine | 3.0.1 | BSD-3-Clause |
| altgraph | 0.17.5 | MIT |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| click | 8.5.1 | BSD-3-Clause |
| click-plugins | 1.1.1.2 | New BSD |
| cligj | 0.7.2 | BSD |
| colorama | 0.4.6 | BSD License |
| copclib | 2.6.3 | BSD |
| dataclasses-json | 0.6.7 | MIT |
| deprecated | 1.3.1 | MIT |
| fastapi | 0.168.5 | MIT |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| laspy | 2.7.0 | BSD-2-Clause |
| lazrs | 0.8.2 | MIT |
| marshmallow | 3.26.2 | MIT License |
| mypy-extensions | 1.2.0 | MIT |
| numpy | 2.4.6 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| opencv-python-headless | 5.1.0.95 | Apache 2.0 |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pefile | 2024.8.26 | MIT |
| piexif | 1.1.3 | MIT |
| pillow | 13.0.0 | MIT-CMU |
| pluggy | 1.7.0 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pygltflib | 1.16.5 | MIT License |
| pygments | 2.21.1 | BSD-2-Clause |
| pyinstaller | 6.22.3 | GPL-2.0-or-later with bootloader exception (see note below) |
| pyinstaller-hooks-contrib | 2026.11 | Apache ; GNU General Public License v2 (GPLv2) |
| pyparsing | 3.3.4 | MIT |
| pytest | 9.2.0 | MIT |
| python-dotenv | 1.2.5 | BSD-3-Clause |
| python-multipart | 0.0.37 | Apache-2.0 |
| pywin32-ctypes | 0.2.3 | BSD-3-Clause |
| pyyaml | 6.0.5 | MIT |
| rasterio | 1.4.4 | BSD |
| setuptools | 84.2.1 | MIT |
| starlette | 1.11.2 | BSD-3-Clause |
| trimesh | 5.2.6 | MIT (The MIT License, full text in metadata) |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspect | 0.9.0 | MIT |
| typing-inspection | 0.4.5 | MIT |
| uvicorn | 0.58.0 | BSD-3-Clause |
| watchfiles | 1.3.0 | MIT |
| websockets | 17.4 | BSD-3-Clause |
| wheel | 0.48.0 | MIT |
| wrapt | 2.5.2 | BSD-2-Clause |

Build and test tools in the lock: pyinstaller 6.22.3 is GPL-2.0-or-later with a bootloader exception that
permits distributing frozen programs under any licence. pyinstaller-hooks-contrib is Apache-2.0 and
GPL-2.0. pytest is MIT.

### Engine and media tools

| Component | Version or pin | License | Status |
|---|---|---|---|
| FFmpeg (`ffmpeg.exe`, copied into the installer) | 9.1.0, SHA-256 pinned in CI | GPLv3-or-later. CI logged the shipped binary (`9.1-essentials_build-www.gyan.dev`) configured with `--enable-gpl --enable-version3`, and it enables GPL libraries such as x264 and x265, so the build is GPL. No non-free flag appears. | **Not yet met.** The installer ships only posEye's GPLv3 `LICENSE.txt`. It carries no FFmpeg licence text and no source offer. Before 1.1, add both to the installer, with the source location of this exact build. That location needs confirming from the distributor, which this environment cannot reach. |
| NodeODM 3.6.2 and OpenDroneMap (container image, pulled at first run, not in the installer) | digest pinned (see `Docs/PINNED_INPUTS.md`) | Verified in the pinned image: NodeODM `package.json` and `LICENSE` are AGPL-3.0 (`/var/www`), and OpenDroneMap `LICENSE` is AGPL-3.0 (`/code`). The image says where its source is (`/var/www/SOURCE`, the NodeODM GitHub repository). | Checked 2026-12-28 by running the pinned digest in Docker. The installer does not ship the image: `third_party/nodeodm.tar` is not in the installer file list. posEye runs the engine as a separate program over HTTP, so posEye's GPLv3 does not extend to it. If a future build bundles `nodeodm.tar`, it must also carry the AGPL notice and this source offer. |

### Desktop (Electron app, bundled into `app.asar` and the installer)

| Scope | Result |
|---|---|
| Production npm dependencies | Mostly MIT, ISC, BSD-2/3, Apache-2.0. Also BlueOak-1.0.0 (permissive), 0BSD, Python-2.0, WTFPL. Two entries are dual: WTFPL OR ISC and WTFPL OR MIT. No GPL or AGPL packages in the production set. |
| Electron | MIT. Chromium and other bundled components carry their own notices, included in the Electron build. |

## Build-only (dev dependencies, not shipped)

- `caniuse-lite` 1.0.30001812: CC-BY-4.0. Used only by build tooling to compute browser targets; it is not in the app bundle.
- `@esbuild/*` (0.28.2) and `@rollup/rollup-*` (4.63.5) platform packages, plus `fsevents`: 50 `dev` entries with no `license` field in their `package.json`. These are the per-platform native binaries of esbuild (MIT) and rollup (MIT), used by the build only. Their upstream packages declare MIT.

## Notes

1. Licence compatibility: posEye is GPLv3. Every shipped permissive licence (MIT, BSD, Apache-2.0, ISC, MPL-2.0, PSF, Zlib, HPND) is compatible with GPLv3 when combined into the program. Apache-2.0 is compatible with GPLv3 specifically.
2. Bundled libraries inside wheels: the opencv-python-headless wheel bundles FFmpeg libraries, which carry their own licence (LGPL-2.1 or GPL, depending on build). Those notices must travel with the installer. This is **not verified**; the wheel's `LICENSE` file should be read before a release.
3. Pillow: the pinned 13.0.0 is the newest on PyPI. The advisory fix is pending (issue #16). Licence is unaffected.
4. Attribution: the installer ships the GPLv3 `LICENSE.txt` only. It carries no third-party notices for the Python packages above, and no FFmpeg licence or source offer (see the FFmpeg row). Those are release-blocking for 1.1. Generating them from the lock with a licence tool is a follow-up; the SBOM (`scripts/make_python_sbom.py`) does not yet record licences.
