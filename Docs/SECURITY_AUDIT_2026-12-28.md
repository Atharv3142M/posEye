# Security audit: desktop IPC and local API (2026-12-28)

Scope: Electron main, preload and renderer IPC (`apps/desktop/electron`), and the FastAPI orchestrator (`apps/orchestrator/src/orchestrator/main.py`). Part of issue #16. Not yet covered: the NSIS installer scripts, the NodeODM container lifecycle (issue #13), and the import parsers.

Method: read the IPC handler list, the preload bridge, and each handler that touches the filesystem, the shell or the network. Checked the source at `main` after PR 54. No dynamic testing was done in this pass.

## What holds

| Area | Evidence |
|---|---|
| Renderer trust | Every privileged IPC handler calls `isTrustedSender`, which checks the webContents id and main frame. |
| Context isolation | `contextIsolation: true`; the preload exposes named functions only. |
| External URLs | `open:external` and window-open/navigation only pass `http:` and `https:` to `shell.openExternal`. |
| Job folder access | `open:job-frames` accepts only a 12-character lowercase hex job id before building a path. |
| Asset download | `/jobs/{id}/assets/{asset}` looks up names in fixed allowlists (`export_files`, `annotations.EXPORTS`) and never joins the name to a path. |
| API token | Random per launch from the desktop app; compared with `secrets.compare_digest`. |
| Bind address | The orchestrator defaults to `127.0.0.1` (`DT_HOST`). |
| CORS | Credentials off; origins come from an explicit list. |

## Findings

1. **Local API without a token (fixed in this branch).** The orchestrator now refuses to start without `DT_API_TOKEN`. `DT_ALLOW_UNAUTHENTICATED=1` is the only opt-out, and it is refused for any non-loopback `DT_HOST`. Covered by `apps/orchestrator/tests/test_startup_auth.py`.

2. **The API accepted any file path for a job, probe or GCP file (addressed in the import-allowlist PR).** The engine now opens a file only when it is (a) chosen in the app's dialog or dropped on the window and granted for this run, (b) under a configured `DT_PROJECT_ROOTS` folder, or (c) already recorded by a job the engine knows. Grants go through `POST /import-grants`, which needs a separate `DT_GRANT_TOKEN`. The desktop main process generates that secret, passes it only to the engine, and never sends it to the renderer, so the ordinary API token cannot grant files (tests: `test_ordinary_api_token_cannot_grant`). Gaps that remain:
   - The renderer can still ask the main process to grant a path through `grant:paths`, because drag-and-drop paths come through the renderer. A compromised renderer could therefore grant any readable file. The main process only checks that the path is an existing file.
   - A local process that can read the desktop's environment or memory can obtain the grant secret. The gate does not defend against a same-user attacker with full access to the app.
   - Paths recorded by existing jobs are trusted, so a tampered project manifest could point a job at another file.

   This limits what clients that do not go through the app's pickers can read. It is not a sandbox.
3. **`asset:save` suggested filename (fixed in this branch).** The renderer's `defaultFilename` now goes through `path.basename` before it reaches the save dialog. This is not covered by a unit test: the handler lives inside `main.cjs` and is not exported.

## Not yet checked

- Zip and archive handling, symlinks in imported project folders, and the handling of malformed SRT, CSV and EXIF input. These belong to the core-pipeline thread.
- Electron `sandbox` setting and CSP in the renderer HTML.
- Installer and uninstaller file operations.
