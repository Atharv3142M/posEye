// Builds the web showcase public/models/showcase-castle.glb from the CC BY 4.0 "manorbier castle" by jaymie.james
// (https://sketchfab.com/3d-models/manorbier-castle-cd62131a26af4f19a80ece8881f0b13e), fetched from its Zenodo mirror
// (https://zenodo.org/records/10341228, file cd62131a26af4f19a80ece8881f0b13e.glb, 15,768,624 bytes).
// Modifications: normals dropped (rendered unlit), geometry welded and simplified, texture re-encoded as WebP, Draco compressed.
// Dev-only tooling, kept out of package.json. Run from an empty scratch folder:
//   npm i @gltf-transform/core@4.5.1 @gltf-transform/extensions@4.5.1 @gltf-transform/functions@4.5.1 draco3dgltf sharp meshoptimizer@0.22
//   node <repo>/website/scripts/build-castle-glb.mjs <in.glb> <out.glb> [ratio=0.25] [webpQuality=80]
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { draco, prune, simplify, textureCompress, weld, join, flatten, dedup } from '@gltf-transform/functions';
import { MeshoptSimplifier } from 'meshoptimizer';
import draco3d from 'draco3dgltf';
import sharp from 'sharp';

const [input, output, ratio = '0.25', quality = '80'] = process.argv.slice(2);
if (!input || !output) throw new Error('usage: build-castle-glb.mjs <in.glb> <out.glb> [ratio] [webpQuality]');

const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({
    'draco3d.decoder': await draco3d.createDecoderModule(),
    'draco3d.encoder': await draco3d.createEncoderModule(),
  });

const doc = await io.read(input);
for (const mesh of doc.getRoot().listMeshes()) {
  for (const prim of mesh.listPrimitives()) prim.setAttribute('NORMAL', null);
}

await MeshoptSimplifier.ready;
await doc.transform(
  dedup(),
  flatten(),
  join(),
  weld(),
  simplify({ simplifier: MeshoptSimplifier, ratio: Number(ratio), error: 0.0008 }),
  prune(),
  textureCompress({ encoder: sharp, targetFormat: 'webp', quality: Number(quality) }),
  draco({ quantizePosition: 14, quantizeTexcoord: 12 }),
);
await io.write(output, doc);
let tris = 0;
for (const m of doc.getRoot().listMeshes()) for (const p of m.listPrimitives()) tris += p.getIndices().getCount() / 3;
console.log('wrote', output, 'triangles', tris);
