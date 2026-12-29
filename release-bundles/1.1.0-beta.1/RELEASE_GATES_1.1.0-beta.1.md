# Release gates: 1.1.0-beta.1

Candidate: main at 5e5d7f3 (PR 152 merged). Checked 2026-12-28. Nothing is tagged, built for release or published. Publishing is the owner's decision. Main is frozen for the beta: this bundle is the only place the release evidence lives, so main's docs are unchanged.

Gates are from section 10 of the mandate.

## 1. Beta gates (1.1.0-beta.N)

A beta may be published as a prerelease, not "latest", when package and test checks pass and known gaps are disclosed.

| Gate | State | Evidence |
| --- | --- | --- |
| Version strings agree | Pass | `test_release_versions.py` in the Python run on 5e5d7f3. |
| Python tests | Pass | 633 passed, 1 skipped, 0 failed, Linux, `pytest apps/pipeline apps/orchestrator`. Windows CI on run 52398375436: pass. |
| Desktop tests, typecheck, build | Pass, Linux | `npm test` as non-root under xvfb: 164 passed, 2 skipped, 0 failed. Typecheck and `npm run build` pass. The root-only Draco test fails as root, which is the known root-only issue. |
| Installer build, install, run, uninstall | Pass, CI | Windows CI run 52398375436, desktop job: success. |
| Upgrade over 1.0.0 (installer) | Pass, CI | `smoke-upgrade.cjs` in the desktop job: success. |
| FFmpeg minimal build and notices | Pass, CI | FFmpeg minimal build job: success. `ffmpeg.exe` SHA-256 `acc015ac336b2c37246b4be54eb1b61a0d97b01d4678d4834f9abf61290f7afd` (from the job's BUILD-INFO). |
| Real engine, CPU, current main | Pass, Linux source run | Job b1e7b590d8e1 on 5e5d7f3, NodeODM 3.6.2 (digest `sha256:fcd99eb…`), first 20 s of Path5 at Fast: ready, 48 kept, 48 aligned, OpenSfM reconstruction 0 with 48 images. Used the Linux ffmpeg on this machine, not the shipped Windows binary. |
| 3D view is drawn in the installed app | Pass, CI (not by eye) | Smoke test in CI: the 3D view has a WebGL context and draws the model, and a pixel check requires a sensible share of differing pixels. The screenshot is uploaded as an artifact; it has not been looked at by a person. |
| Repeat build of the installer | **Not done** | `Docs/REPEAT_BUILD_CHECK.md` says the Windows installer is not reproducible yet. Only the SBOM generator was run twice, with identical output. |
| Installer hash in the release bundle | **Open** | Not downloaded from CI from this environment (blob storage is refused by the proxy). Fill in `SHA256SUMS.txt` and run `verify-release.ps1` on the owner's PC. |
| FFmpeg source offer | Ready in bundle, link pending | FFmpeg 9.1 archive and zlib 1.3.1 archive are in `sources/`, hashes match the pins. The FFmpeg release signature is not checked here. The release page must link them. |
| Notices | Pass, CI | Notices packaged; the packaged-notices check in CI passes. |
| Docs reliable | Pass | Notes updated for the minimal FFmpeg, AV1, testing, and open items. |

## 2. Gates not met for stable or rc (section 10, 1.1.0-rc.N and 1.1.0)

These block a stable or rc. They are disclosed in the beta notes.

- **Clean Windows 11 install with the engine absent.** Not done (issue 13). Required for rc and stable.
- **Packaged resume and queue with the real engine.** Only a stand-in engine runs in CI. Required for rc and stable.
- **Packaged upgrade with a real saved project on a clean PC.** Not done. The CI upgrade test does not use a saved project.
- **Signing.** The installer is unsigned. Smart App Control may block it. Section 10 says prerelease status is kept until signing and clean-PC validation are done.
- **Repeat build of the installer.** Not reproducible yet.
- **Variable frame-rate and legacy Autel real-flight tests** (issues 18 and the VFR gap). No licensed footage.
- **Accuracy evidence is one flight.** Not an accuracy claim.

## 3. Known limitations (disclosed in the release notes)

See the release notes' Known issues section, including camera heights, Fast not repeatable, one-flight accuracy, provisional comparison, unsigned installer, AV1 not opening, and the frame-filter trade-off.

## 4. Decision

The beta can be published as a prerelease, as "pre-release", not "latest", once: (a) the installer is downloaded from CI and its hash is checked with `verify-release.ps1`, (b) the FFmpeg source links are on the release page, (c) the owner approves. Stable and rc stay blocked until section 2 is cleared.
