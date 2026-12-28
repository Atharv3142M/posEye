# Pinned build and runtime inputs

Recorded 2026-12-28 for issue #16. Each row says what is pinned, how strictly, and where that is enforced.

| Input | Pin | Strength | Where enforced |
|---|---|---|---|
| NodeODM engine image (CPU) | `opendronemap/nodeodm:3.6.2` | tag only | `apps/desktop/electron/main.cjs`, `apps/desktop/electron/nodeodm_plan.cjs`, `apps/orchestrator/src/orchestrator/system.py`, `docker-compose.yml`, `scripts/provision-docker.ps1` |
| NodeODM engine image, digest | `sha256:fcd99eb23d8db194a7d1dc95f029f518283b3d6be32dd64422395f4e7af56720` (manifest list for tag 3.6.2, read from Docker Hub on 2026-12-28) | recorded, not used | nowhere yet |
| FFmpeg (installer and CI) | version 9.1.0, SHA-256 `ED8F66CB877087A96F5BBB40A2944F0E764F2AD8870D5CB647360D912E62BC07` | version and hash checked in CI | `.github/workflows/ci.yml` |
| Python backend | hash-pinned `scripts/requirements-windows.lock` (sha256 per file) | hashes enforced by pip | CI `--require-hashes` |
| Python SBOM | `sbom/sbom-python.cdx.json`, generated from the lock | generated in CI | `scripts/make_python_sbom.py` |
| Desktop dependencies | `apps/desktop/package-lock.json` | lock, `npm ci` | CI |
| Desktop SBOM | CycloneDX from `npm sbom` | generated in CI | `.github/workflows/ci.yml` |
| GitHub Actions | commit SHAs | pinned | `.github/workflows/ci.yml` |

## Not yet pinned

- **Engine image by digest.** The app pulls and checks the image by tag, and several comparisons require the exact string `opendronemap/nodeodm:3.6.2`. Pinning by digest means changing those comparisons to accept `image@sha256:…`, as the GPU check already does. That is part of the Docker and NodeODM lifecycle work (issue #13), so it is not changed here.
- **Repeat builds.** Not yet compared. Two builds of the same commit have not been checked for identical dependency manifests.
- **License inventory.** Not yet generated for the hash-pinned Python lock and the npm tree.
