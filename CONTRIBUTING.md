# Contributing to posEye

Thank you for your interest in contributing to posEye! This project is an open-source, offline-first photogrammetry system for processing drone video into 3D models.

---

## 1. Code of Conduct

All contributors and participants are expected to adhere to our [Code of Conduct](CODE_OF_CONDUCT.md).

---

## 2. Development Setup

### Fast lane: no NodeODM needed

For docs, renderer or startup-logic contributions, run this from the repository root:

```powershell
node --test apps/desktop/tests/docker_startup.test.cjs
cd apps/desktop
npm ci
npx tsc --noEmit
npm run build
```

The startup test uses simulated readiness and doesn't start Docker. For UI work, attach a screenshot and note the theme and window size; use synthetic or redistributable inputs. Run the packaged and real-engine checks when the pipeline, installer or release changes. See the [1.0 plan](Docs/RELEASE_PLAN_1.0.md) and [contributor roadmap](Docs/GROWTH_AND_CONTRIBUTION.md).

### Prerequisites
- Windows 10 (Build 19041+) or Windows 11 (64-bit x64).
- Python 3.11+.
- Node.js 22.12+ and npm (CI uses 24).
- Git.
- Docker Desktop with WSL2 backend.

### Setup Instructions
1. Fork and clone the repository:
   ```powershell
   git clone https://github.com/<your-username>/posEye.git
   cd posEye
   ```
2. Initialize the Python virtual environment and dependencies:
   ```powershell
   .\scripts\setup.ps1
   ```
3. Provision the static FFmpeg binary:
   ```powershell
   .\scripts\fetch-ffmpeg.ps1
   ```
4. Install desktop frontend dependencies:
   ```powershell
   cd apps\desktop
   npm ci
   cd ..\..
   ```
5. Start NodeODM container (optional for API development, required for reconstruction):
   ```powershell
   .\scripts\nodeodm-up.ps1
   ```

---

## 3. Development Workflow

### Running in Development Mode
To launch the Electron shell with live React Vite hot module replacement:
```powershell
cd apps\desktop
npm run dev:electron
```

To run the Python Orchestrator API directly:
```powershell
$env:DT_API_TOKEN = 'dev-token'   # required: the API refuses to start without it
.\.venv\Scripts\python.exe -m orchestrator.main
```

For local tests without a token, set `DT_ALLOW_UNAUTHENTICATED=1` (loopback only). The desktop app always sets a token.

---

## 4. Coding Standards

- **Python:**
  - Follow PEP 8 guidelines.
  - Use explicit type annotations where feasible.
  - Do not use broad exception handlers (`except Exception: pass`) that obscure underlying network or file errors.
- **TypeScript / React:**
  - Follow strict TypeScript type checking (`strict: true`).
  - Use functional components with hooks.
  - Maintain the existing CSS variable architecture (`[data-theme="dark"]`) in `globals.css`.
- **Geospatial Integrity:**
  - Never fabricate or guess geographic coordinates. If telemetry is unavailable, explicitly disclose that models are rendered in relative "model units".

---

## 5. Pre-Submission Checklist

Before creating a pull request, verify that all local checks pass:

```powershell
# 1. Run Python tests; report skipped fixtures separately
.\.venv\Scripts\python.exe -m pytest apps\pipeline apps\orchestrator -v

# 2. Run desktop tests on a graphical host with Electron installed
cd apps\desktop
npm test

# 3. Frontend typecheck and production build
npx tsc --noEmit
npm run build

# 4. Verify Electron packaging
npx electron-builder --win --dir
```

---

## 6. Commit Message Guidelines

We use conventional commit messages:
- `feat:` A new user-facing feature.
- `fix:` A bug fix.
- `docs:` Documentation changes.
- `refactor:` Code improvements without functional changes.
- `test:` Adding or improving tests.
- `chore:` Build scripts, dependencies, or tool configuration.

Example:
```
feat(pipeline): support DJI Mavic 3 subtitle telemetry format
fix(viewer): preserve double-sided material rendering on camera reset
```

---

## 7. Submitting a Pull Request

1. Create a short-lived branch from `main` named for the change: `feat/`, `fix/`, `docs/`, `chore/`, `test/`, `hotfix/` plus a short name (for example `fix/export-button-safari`). One branch per coherent task.
2. Commit your changes with descriptive messages.
3. Push the branch: `git push -u origin fix/export-button-safari`.
4. Open a Pull Request against the `main` branch of `Atharv3142M/posEye`. Fill in the checklist, including the branch deletion item.
5. Ensure all GitHub Actions CI checks are green.
6. Merge, then delete the branch (see Branch lifecycle below).

### Branch lifecycle

- Long-lived branches are `main` (the next version), `website` (the public site; a merge publishes it) and `release/1.0` (maintenance for 1.0.x). Nothing else is long-lived. Do not create a new long-lived branch without a reason written in an issue.
- Every other branch is temporary. Delete its remote head branch as soon as its pull request is merged. GitHub's "Automatically delete head branches" setting does this for you once it is on; if a branch survives a merge, delete it by hand.
- Do not stack pull requests on other feature branches. Target `main` (or `website` or `release/1.0` for those branches) so each merge lands where it is used.
- Never force-push or rewrite a shared branch. Published tags and releases are immutable.
- Before deleting an abandoned, unmerged branch, check its commits are either merged elsewhere or recorded in an issue. Ask the maintainer if unsure.
- Prune stale local references regularly: `git fetch --prune`, then delete local branches whose remote is gone and whose commits are merged.
- Reuse an existing issue instead of opening a duplicate.

### What CI runs

CI is one workflow, `.github/workflows/ci.yml`, with two Windows jobs:

- **Pipeline and orchestrator tests** (about 2 minutes): the Python test suites, with the pinned FFmpeg build.
- **Desktop build** (about 6 to 9 minutes): TypeScript typecheck, desktop unit tests, the Vite bundle, the Electron package and the NSIS installer. It then installs, runs and uninstalls that installer, and upgrades from the published 1.0.0 installer.

Which jobs run depends on what changed:

- A pull request that changes only Markdown files or `Docs/`-style documentation skips both Windows jobs. A skipped job counts as passed.
- Any other change to a pull request runs everything.
- A push to `main` runs everything. A new push to a pull request cancels the run still going for it.
- The FFmpeg and library source bundle is built only for release tags, plus once a week and on a manual run.

Use the Actions tab's manual run to rebuild the library source bundle outside a release.


A review-ready PR needs a reproduction or screenshot (when applicable), the expected behavior, checks actually run, and explicit gaps. Never upload unreviewed logs, private footage, coordinates, or local paths.
