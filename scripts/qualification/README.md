# Release qualification helpers

Used for `Docs/RELEASE_QUALIFICATION_v0.2.0.md`. They build a stand-in flight from the RTK
[Helenenschacht](https://github.com/OpenDroneMap/odm_data_helenenschacht) stills (GPL-3.0) and drive the real renderer.

```bash
# 1. Stills → 43 s video + DJI-style SRT carrying each still's own EXIF GPS
python -I build_video.py <helenenschacht>/images <out>          # writes <out>/flight.mp4, flight.SRT
# 2. After posEye pauses for GCPs: map the dataset's marks onto the extracted frame names
python -I map_gcps.py <helenenschacht>/images <job>/extract/frames <helenenschacht>/GCP/gcp_list.txt tags.json
# 3. With the orchestrator on :8765 (DT_API_TOKEN=qual, DT_ALLOWED_ORIGINS=http://127.0.0.1:5173)
#    and `npx vite preview --port 5173` serving apps/desktop/dist:
node tag_ui.cjs <jobId> tags.json <screenshot dir>   # marks, exports and submits in the tagger UI
node viewer_ui.cjs <jobId> viewer.png                # captures the viewer's georeference text
```

Run the `.cjs` files from `apps/desktop` so `require("playwright")` resolves.
