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

2. **The API accepts any file path for a job or probe** (`videoPath` in `CreateJob` and the probe request, `main.py` lines ~260, ~655, ~853). Anything holding the token can point the probe or a job at any file the user can read. Severity: medium for a local API. Proposed fix: accept only files from the dialog or a configured import folder, or at least check the extension and that the file is a regular file. Not changed here: it touches the import path that the core-pipeline thread is working on.

3. **`asset:save` suggested filename (fixed in this branch).** The renderer's `defaultFilename` now goes through `path.basename` before it reaches the save dialog. This is not covered by a unit test: the handler lives inside `main.cjs` and is not exported.

## Not yet checked

- Zip and archive handling, symlinks in imported project folders, and the handling of malformed SRT, CSV and EXIF input. These belong to the core-pipeline thread.
- Electron `sandbox` setting and CSP in the renderer HTML.
- Installer and uninstaller file operations.
