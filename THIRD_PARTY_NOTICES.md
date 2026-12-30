# posEye — Third-Party Notices & Open Source Attributions

posEye incorporates, bundles, or interfaces with several open-source and third-party libraries and binaries. This document provides notice of the licenses and copyright terms governing these components.

---

## 1. Bundled Binary Distributions

### FFmpeg (Static Windows x64 Binary)
- **Component:** `ffmpeg.exe` (bundled in application `resources/`)
- **License:** GNU General Public License v3.0. The bundled gyan.dev "essentials" build is configured with `--enable-gpl --enable-version3`, so the LGPL does not apply to it.
- **Origin / Source:** Compiled from official sources via [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) / [FFmpeg Project](https://ffmpeg.org).
- **Notice:** FFmpeg is a trademark of Fabrice Bellard, originator of the FFmpeg project. Source code and compilation scripts for the distributed build are available at the links below.
- **Exact build:** [`ffmpeg-9.1-essentials_build.zip`](https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip) (SHA-256 `B9BBBB3ACECE000CBEEC994F856649354E52C773807841E78908374B24D658FD`), `ffmpeg.exe` SHA-256 `ED8F66CB877087A96F5BBB40A2944F0E764F2AD8870D5CB647360D912E62BC07`. The same `ffmpeg.exe` is in the [`.7z` package](https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.7z) (SHA-256 `835B9A733445BA7A56A37A26CF7BDE84E2F3CE7DA2A8EC984276BB2ABB1B922C`). Only the `.7z` contains `README.txt`, which gives the build's configuration, its libraries and their versions. The `.zip` has no README. The builder's README names the source as [FFmpeg commit 74e4393595](https://github.com/FFmpeg/FFmpeg/commit/74e4393595); that commit was not checked from here. The full library list with versions, source links and SHA-256 values is in [`third_party/ffmpeg-notices/LIBRARY_SOURCES.tsv`](third_party/ffmpeg-notices/LIBRARY_SOURCES.tsv).
- **FFmpeg 9.1 source archive:** [`ffmpeg-9.1.tar.xz`](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz) (SHA-256 `1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433`), with its [signature](https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz.asc) checked against the FFmpeg release key `FCF986EA15E6E293A5644F10B4322F04D67658D8`.
- **Licence text, build configuration and source offer:** packaged as `resources/ffmpeg-notices/` (`README.txt`, `COPYING.GPLv3`, `ffmpeg-buildconf.txt`). See `third_party/ffmpeg-notices/README.txt`.
- **When the build changes:** update this entry together with `FFMPEG_VERSION` and `FFMPEG_SHA256` in `.github/workflows/ci.yml`.

### PyInstaller Bootloader (Compiled Orchestrator)
- **Component:** `posEye.Orchestrator.exe` (bundled in application `resources/`)
- **License:** GNU General Public License v2.0 with a Special Exception (PyInstaller Exception).
- **Notice:** The standalone executable produced by PyInstaller contains the PyInstaller bootloader. The PyInstaller exception permits bundling and redistributing programs created with PyInstaller under terms of the author's choice without requiring the entire output work to be licensed under GPLv2.

---

## 2. Integrated Photogrammetry Core

### OpenDroneMap (ODM) / NodeODM
- **Component:** Docker container image `opendronemap/nodeodm:3.6.2` (pinned)
- **License:** GNU Affero General Public License v3.0 (AGPL-3.0), for both NodeODM and ODM
- **Copyright:** (c) 2014-2026 OpenDroneMap contributors
- **Notice:** posEye communicates with NodeODM over standard local HTTP REST and WebSocket APIs (`http://localhost:3000`). The image is downloaded unmodified from Docker Hub on first launch; it is not part of the posEye installer. Source code is available at https://github.com/OpenDroneMap/NodeODM and https://github.com/OpenDroneMap/ODM.

---

## 3. Desktop Application & Viewer Libraries

### Electron
- **License:** MIT License
- **Copyright:** (c) Electron contributors / OpenJS Foundation
- **Permission Notice:**
  ```
  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files (the "Software"), to deal
  in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
  copies of the Software, and to permit persons to whom the Software is
  furnished to do so, subject to the following conditions:
  The above copyright notice and this permission notice shall be included in all
  copies or substantial portions of the Software.
  ```

### Three.js
- **License:** MIT License
- **Copyright:** (c) 2010-2026 Three.js authors
- **Includes:** the Draco decoder, Apache License 2.0, (c) Google
- **Permission Notice:**
  The MIT License applies to the Three.js 3D rendering engine, OrbitControls, and GLTFLoader modules used in posEye's 3D inspection viewport.

### React, React-DOM & React Router
- **License:** MIT License
- **Copyright:** (c) Meta Platforms, Inc. and affiliates; (c) Remix Software Inc.

### Leaflet
- **License:** BSD 2-Clause License
- **Copyright:** (c) 2010-2023 Volodymyr Agafonkin; (c) 2010-2011 CloudMade

### Vite
- **License:** MIT License
- **Copyright:** (c) 2019-present Evan You & Vite contributors

---

## 4. Python Backend & Preprocessing Libraries

### OpenCV (`opencv-python-headless`)
- **License:** Apache License 2.0
- **Copyright:** (c) OpenCV team and contributors

### NumPy
- **License:** BSD 3-Clause License
- **Copyright:** (c) 2005-2026, NumPy Developers

### Piexif
- **License:** MIT License
- **Copyright:** (c) 2019 hMatoba

### FastAPI & Starlette
- **License:** MIT License
- **Copyright:** (c) 2018-present Sebastián Ramírez; (c) Encode OSS Ltd

### Uvicorn
- **License:** BSD 3-Clause License
- **Copyright:** (c) Encode OSS Ltd

### Trimesh
- **License:** MIT License
- **Copyright:** (c) 2019 Michael Dawson-Haggerty

### PyGLTFlib
- **License:** MIT License
- **Copyright:** (c) 2019 Luke Miller

### Pillow
- **License:** MIT-CMU (HPND)
- **Copyright:** (c) 2010 Jeffrey A. Clark and contributors; (c) Secret Labs AB; (c) Fredrik Lundh

### Rasterio, with GDAL and PROJ
- **License:** BSD 3-Clause (Rasterio), MIT (GDAL, PROJ). The rasterio wheel also carries the libraries GDAL uses, among them GEOS (LGPL 2.1), libtiff, libjpeg, SQLite, HDF5, netCDF, OpenJPEG, OpenSSL and curl, each under its own license.
- **Copyright:** (c) 2013-2021 Mapbox and Rasterio contributors; (c) Frank Warmerdam, Even Rouault and others
- **Source:** https://github.com/rasterio/rasterio, https://github.com/OSGeo/gdal, https://github.com/OSGeo/PROJ, https://github.com/libgeos/geos
- **Data:** PROJ includes the EPSG Geodetic Parameter Dataset, (c) IOGP, used under the [EPSG terms of use](https://epsg.org/terms-of-use.html).

### Pydantic, psutil & websockets
- **License:** MIT (Pydantic), BSD 3-Clause (psutil, websockets)
- **Copyright:** (c) Pydantic Services Inc. and contributors; (c) Giampaolo Rodola; (c) Aymeric Augustin and contributors

### HTTPX
- **License:** BSD 3-Clause License
- **Copyright:** (c) 2019 Encode OSS Ltd

---

## 5. Summary of Redistribution Obligations

1. **Reciprocal Source Availability:**
   - Any distribution containing the GPLv3 posEye application must make available the complete corresponding source code under the GNU General Public License v3.0.
2. **Attribution & Notice Preservation:**
   - All notices, copyright lines, and disclaimer clauses contained in this document must be preserved in binary distributions and derivative source packages.
3. **No Trademark Grant:**
   - Nothing in this repository or in the third-party licenses grants permission to use the trade names, trademarks, or service marks of the respective authors or projects without prior written permission.

