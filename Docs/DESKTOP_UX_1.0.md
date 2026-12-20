# posEye desktop UX: a workstation for flight footage

**Design goal:** Make the terrain/model the reason to open the app. Show the one thing that needs attention now, rather than make each section look like a generic dashboard. Use plain names, concise metadata and controls close to the work.

## Evidence from the current app

The 0.2.0 [standard viewer](qualification_v0.2.0/viewer_standard.jpg), [GCP viewer](qualification_v0.2.0/viewer_gcp_control.jpg), and [tagger](qualification_v0.2.0/tagger_marked.jpg) were captured against the renderer, not the marketing site or a clean Windows install. They show low-contrast light-mode labels, an overloaded viewer toolbar, repeated capture/export paths, and a tagger draft-loss warning. These are app UI issues even though the marketing site has its own redesign.

## Build sequence

1. **Projects and Setup:** Lead with New project and a quiet recent-project list. Show one recovery card when dependencies need attention. Separate checking, preparing Docker, downloading the pinned engine, starting it, Ready and action-needed. Provide Retry setup where possible, one link to instructions and a safe diagnostics path. Only claim measured percent where it is determinate; keep setup background work separate from the current project.
2. **Import:** Use two clear file slots (flight video, optional matching telemetry). Inspect duration/resolution, GPS coverage and compatibility; show precise reasons if unsupported. Describe presets by outputs and cost, not fixed timing from one machine. If no usable GPS, get a clear relative-mode choice. Handle late probe responses and obsolete telemetry before allowing start.
3. **Process:** Center the current stage and show completed stages in a compact timeline. Keep logs available without treating them as the main UI. Show retryable failure and interrupted explicitly. Only offer Resume if state actually resumes from the last verified stage; otherwise say Retry reconstruction. Protect user files and leave previous results available.
4. **Review and export:** Canvas first, one inspector, fit/orbit/pan/measure, and one export location. Preview layers are separate from export-only assets. Keep the scale/quality state visible when the inspector is closed. Use honest labels: Relative, Consumer GNSS, GCP control (no independent checkpoints). Show unavailable formats with a reason; save paths and cancel behavior must be predictable. Avoid claims about a raster's coordinate reference system if it isn't read from the job.
5. **Visual language:** Neutral graphite/slate with one cool accent for active selection; semantic warnings/errors have text labels in addition to color. Use a consistent 4/8/16 spacing rhythm and restrained radius, with monospace only for coordinates and logs. Use native Windows typography. De-emphasize grids and secondary numbers so the terrain is legible, without altering geometry. Both themes are first-class.

## Acceptance matrix

- Snapshot default/minimum width, 1280×720 and 1600×1000, with light and dark themes. Verify fixed controls at Windows 100/125/150% scaling and keyboard-only navigation. Regular text target 4.5:1; non-text control/focus indicators 3:1; no clipping/overflow of core actions; honor reduced motion.
- Test first-run sequence, failed → retry → Ready, empty projects, a long name, interrupted job, no WebGL, viewer loading/error, and every export present versus missing. Status notices must not read every log line aloud.
- Keep real GLB/Draco loading, source geometry, accuracy disclosure, export destination and formats under regression coverage. Compare repeatable screenshots against the same fixture. Marketing assets use genuine reconstructed output, not third-party sample models presented as reconstituted results.
