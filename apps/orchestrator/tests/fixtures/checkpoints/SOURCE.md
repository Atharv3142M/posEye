# Checkpoint fixture (real capture)

Cut from a real run on 2026-12-27 with the flight of the 0.2.0 qualification: [Helenenschacht](https://github.com/OpenDroneMap/odm_data_helenenschacht)
(GPL-3.0) stills `MAX_0020` to `MAX_0062`, made into a video by `scripts/qualification/build_video.py`, prepared by posEye at 3 fps and
reconstructed by `opendronemap/nodeodm:3.6.2` at Fast. Of its five surveyed points, `gcp1`, `gcp2` and `gcp5` went to the engine
(`gcp_list.txt`). `gcp3` and `gcp4` were chosen before the run and kept out of it (`checkpoints.txt`).

The engine's files are unedited, except that `shots.geojson` keeps only the frames with marks. All marks are the dataset's own.

The model fits its three control points to within 1 cm and misses the two checkpoints by 0.40 and 1.05 m, nearly all of it in
height. That is a result of this run (lowest quality, three control points) and no statement about other flights.
