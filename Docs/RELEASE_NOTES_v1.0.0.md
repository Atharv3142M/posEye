# posEye 1.0.0

The first stable release. The installer is not signed. The clean Windows 11 install test was waived by the owner before release and has **not** been run. Known limits are listed below and in the [release plan](RELEASE_PLAN_1.0.md).

## What is better

- **The quality setting now works.** In earlier versions Fast, Balanced and High all ran with the same engine defaults. Expect different results and run times.
- **The LAZ export is the full point cloud.** Earlier versions could save one small preview tile instead. Export again from finished projects.
- **GPS is read from current DJI drones** and from older DJI, Matrice 300 and Autel files. If an earlier version said your SRT had no positions, try again.
- **Setup finishes in one launch.** Start posEye with Docker closed and it carries on to *Engine ready*. Problems are explained, with *Retry setup*.
- **Models show their real colours**, in posEye and in the exported GLB.
- **A new interface**, light and dark, with input checks before you start.
- Closing the app stops everything it started, except Docker Desktop and the reconstruction engine.

## What you need

| | |
| --- | --- |
| Windows | Windows 11 x64. Windows 10 may work but is not tested. |
| Docker Desktop | Installed, with Linux containers (WSL 2). Free for personal, education, non-commercial open source and small business use; larger companies need a paid plan. Check [Docker's terms](https://docs.docker.com/subscription-billing/desktop-license/). |
| Memory and disk | 16 GB or more, and 25 GB free. |
| Internet | Once, to download the reconstruction engine (about 3 GB on disk). |

## Known limitations

- **Accuracy has not been measured** against surveyed points. Distances are approximate. Not for surveying.
- **Results depend heavily on the flight.** Slow flights that circle or cross the subject work best. One fast, straight pass can leave holes and broken areas, especially beside water.
- posEye does not read RTK fix status or state a vertical datum.
- Ground control points are experimental and can only show fit, not accuracy.
- An interrupted reconstruction has to be started again.
- Windows shows an "unknown publisher" warning because the installer is not signed. Check the SHA-256 against `SHA256SUMS.txt` first.
- **PCs with Smart App Control turned on may block posEye.** Windows offers [no exception for a single app](https://support.microsoft.com/en-us/windows/smart-app-control-frequently-asked-questions-285ea03d-fa88-4d56-882e-6698afdb7003). Check its state in *Windows Security > App & browser control* before installing.
- The clean Windows 11 install test has not been run, and the first launch with the engine image absent has been tested only from source on Linux and on a developer PC.
- **PCs with Smart App Control turned on may block posEye completely.** Windows offers [no exception for a single app](https://support.microsoft.com/en-us/windows/smart-app-control-frequently-asked-questions-285ea03d-fa88-4d56-882e-6698afdb7003). See its state in *Windows Security > App & browser control*.

## Upgrade, go back, remove

- **Upgrade:** close posEye and run the new installer. Projects in `%APPDATA%\poseye-desktop\jobs` are kept.
- **Go back:** uninstall, then install 0.1.9 from the [releases page](https://github.com/Atharv3142M/posEye/releases). Copy `%APPDATA%\poseye-desktop` somewhere safe first; opening 1.0 projects in 0.1.9 is not tested.
- **Remove:** uninstalling keeps your projects. Delete `%APPDATA%\poseye-desktop` to remove them. The engine stays in Docker: remove the `poseye-nodeodm` container and the `opendronemap/nodeodm:3.6.2` image there if nothing else uses it.

Help: [Troubleshooting](TROUBLESHOOTING.md). Report problems with the [issue forms](https://github.com/Atharv3142M/posEye/issues/new/choose).
