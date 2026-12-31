# posEye website

Vite multipage site published to GitHub Pages under `/posEye/` from the `website` branch
(`.github/workflows/deploy-website.yml`).

```powershell
cd website
npm ci
npm run build    # output in website/dist, base /posEye/
npm run preview  # serves dist at http://localhost:4173/posEye/
```

Routes: `/`, `/pipeline/`, `/viewer/`, `/architecture/`, `/docs/`, `/faq/`, `/download/`, `/contact/`.

## Checks

```powershell
npm run build
npm run preview                                          # keep this running
node tests/smoke.mjs http://localhost:4173/posEye/       # all pages, six widths, links, media, video, captions, slider, 3D Lab, download, no JavaScript
npm run release:check                                    # src/release.json against GitHub
npm run test:visual:update                               # writes screenshot baselines for this machine
npm run test:visual                                      # compares with them
```

Set `BROWSER=firefox` or `BROWSER=webkit` to run the smoke test in another installed Playwright browser.
Screenshot baselines depend on the operating system. The Windows ones were removed when the pages were redesigned; write new ones on Windows.

## After a stable release

Run `npm run release:update` and commit `src/release.json`. The build puts its values wherever a page says `{{release.version}}`,
`{{release.installer}}` and so on. The download page also asks GitHub for the newest stable release (never a pre-release) when someone opens it.

## Home page

- `src/pages/home.js` only runs the comparison slider and the switch from trailer to full film. Without it both pictures show and the film link opens the file.
- The hero line is one CSS animation; with reduced motion it stays still.
- The seven steps are sticky figures in one grid (`src/styles/home.css`). Each slides over the one before. No scroll script.
- The videos have `preload="none"`: nothing is fetched until someone presses play.

## Assets and provenance

Model licences are separate from the site's code licence.

| File | What it is | Source and licence | Notes |
|---|---|---|---|
| `public/models/stage-field.glb` | 3D Lab, first model (4.7 MB, all 211,870 triangles) | Drone footage: [JB3D](https://zenodo.org/records/22787920) (Hermann, Böhmer, Hinz and Weinmann), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | **Made with posEye** 1.1.0b1 (development version, commit `e2db857255b9198423c51e6e19f9db4003d95f6b`, medium preset, NodeODM 3.6.2). Modified through excerpting, retiming, lens undistortion, banner lettering softening and 3D reconstruction. Packed with `scripts/build-reconstruction-glb.mjs`: WebP textures at original size, Draco. Local coordinates only, no map position. |
| `public/media/{hero,hero-mesh,hero-tall,hero-tall-mesh,frame,frames,path,cameras,geometry,model,behind,output-*,app,ortho-full}-*` | Home page pictures: `frame` and `frames` are the original footage, `app` is a screenshot of the posEye viewer, the rest are renders of that run's own files | As above | 3840 x 2160 renders, downscaled only. AVIF at each width and one WebP fallback |
| `public/media/social-1200x630.jpg`, `film-poster-1280.webp` | Link preview, video poster | As above | |
| `public/video/posEye-trailer-1080p.mp4` | 30 s trailer (11.8 MB), captions in the picture | As above | Encoded from the master with x264 CRF 25, SSIM 0.966 |
| `public/video/posEye-beyond-the-frame-1080p.mp4`, `.en.vtt` | 2 min film (37.3 MB) and its captions | As above | Encoded from the uncaptioned master with x264 CRF 27, SSIM 0.957 |
| `public/media/path5-*.webp` | Second orthophoto example | Path5, Yeom, Seokwon, 2025, [doi.org/10.5281/zenodo.17990832](https://doi.org/10.5281/zenodo.17990832), CC BY 4.0 | Made with a posEye development build, cropped and resized |
| `public/models/showcase-castle.glb` | 3D Lab, second model (562 KB, 120,935 triangles) | "manorbier castle" by jaymie.james, [Sketchfab](https://sketchfab.com/3d-models/manorbier-castle-cd62131a26af4f19a80ece8881f0b13e), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Downloaded from the Objaverse mirror on [Zenodo](https://zenodo.org/records/10341228) (`cd62131a26af4f19a80ece8881f0b13e.glb`, 15,768,624 bytes, sha256 `37a3996c...b50d9`). Licence re-checked on Sketchfab on 2026-12-19: still CC BY 4.0. | Third-party drone photogrammetry, **not made with posEye**. Modified: simplified to 30%, texture re-encoded as WebP, Draco-compressed, normals dropped. |
| `public/models/coastal-cliff.glb` | Comparison model in the 3D Lab | Poly Haven "Coastal Cliff 01", CC0 (per the previous site's credit) | Not made with posEye |

Rebuild the castle GLB (dev-only tooling, run from an empty scratch folder; see the header of the script):

```powershell
curl.exe -L -o manorbier.glb https://zenodo.org/api/records/10341228/files/cd62131a26af4f19a80ece8881f0b13e.glb/content
node <repo>/website/scripts/build-castle-glb.mjs manorbier.glb <repo>/website/public/models/showcase-castle.glb 0.3 82
```

The film masters are not in this repository. Do not add them: only the web versions above belong here.
