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

## Home page scroll scene

- `src/pages/home.js` is the only script the home page loads up front. It adds no GSAP or Three.js.
- On wide, mouse-driven screens (min-width 1024px, hover, fine pointer), without reduced motion and with WebGL,
  it imports `src/lib/home-story.js` after `load`. That module brings in GSAP ScrollTrigger, Three.js and the GLB.
- One normalized progress value drives everything in `src/lib/castle-scene.js`: a Catmull-Rom camera path through
  the `KEYS` poses, the scan plane that turns the model's sampled vertices into textured stone, and the label.
  Scroll is mapped onto that value through anchors at each chapter (`ANCHORS` in `home-story.js`):
  Silhouette 0-0.12, Capture to 0.3, Reconstruct sweep 0.33-0.6, the dive to 0.74, Inspect at 0.9.
- The page renders on demand only (no idle loop), caps the pixel ratio at 1.5 and frees GL resources on teardown.
- The poster image is always in the page and is the LCP element. The canvas only fades in once shaders are compiled,
  and the page returns to the poster if the GLB fails, WebGL is missing, the context is lost or reduced motion is
  switched on. Add `?static` to the URL to disable the scene.
- Touch and narrow layouts never load the scene; each chapter shows a still image (Survey view, Mesh detail, Inspect).
- The 3D Lab deep link `viewer/?model=castle` opens the same model from the closing camera angle.

## Assets and provenance

Model licences are separate from the site's code licence.

| File | What it is | Source and licence | Notes |
|---|---|---|---|
| `public/models/showcase-castle.glb` | Home page and 3D Lab demo (562 KB, 120,935 triangles) | "manorbier castle" by jaymie.james, [Sketchfab](https://sketchfab.com/3d-models/manorbier-castle-cd62131a26af4f19a80ece8881f0b13e), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Downloaded from the Objaverse mirror on [Zenodo](https://zenodo.org/records/10341228) (`cd62131a26af4f19a80ece8881f0b13e.glb`, 15,768,624 bytes, sha256 `37a3996c...b50d9`). Licence re-checked on Sketchfab on 2026-12-19: still CC BY 4.0. | Third-party drone photogrammetry, **not made with posEye**. Modified: simplified to 30%, texture re-encoded as WebP, Draco-compressed, normals dropped. |
| `public/media/poster-*.webp`, `still-*.webp` | Home poster and chapter stills | Rendered from the GLB above with `tools/render-poster.html` | Same licence and credit as the model |
| `public/models/coastal-cliff.glb` | Comparison model in the 3D Lab | Poly Haven "Coastal Cliff 01", CC0 (per the previous site's credit) | Not made with posEye |

Rebuild the castle GLB (dev-only tooling, run from an empty scratch folder; see the header of the script):

```powershell
curl.exe -L -o manorbier.glb https://zenodo.org/api/records/10341228/files/cd62131a26af4f19a80ece8881f0b13e.glb/content
node <repo>/website/scripts/build-castle-glb.mjs manorbier.glb <repo>/website/public/models/showcase-castle.glb 0.3 82
```

Re-render posters after changing a pose: `npm run dev`, open `/posEye/tools/render-poster.html` and screenshot the canvas:
`?p=0&w=1600&h=900` (desktop poster), `?p=0&w=800&h=600&cam=-92,12,-104&at=-4,6,-6` (narrow poster),
`?p=0.62`, `?p=0.5` and `?p=0.9` with `w=1200&h=800` (stills). Convert to WebP. `?ps=0,0.3,0.6` renders a contact sheet.

### Not available yet

- No posEye run of a striking single subject is published. A local posEye run of the CC BY 3.0 Kenilworth Castle
  drone video (Wikimedia Commons) aligned all frames but produced a fragmented mesh with no scale, so it is not used.
- No LAZ point cloud or GeoTIFF orthophoto from a posEye run is published; the page lists those files by name only.
