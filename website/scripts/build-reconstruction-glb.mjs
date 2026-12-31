// Packs a posEye model.glb for the web: WebP textures at their original size, Draco geometry. No triangles are removed.
// Dev-only. In an empty folder: npm i @gltf-transform/core @gltf-transform/extensions @gltf-transform/functions draco3dgltf sharp
// then: node build-reconstruction-glb.mjs <model.glb> <out.glb> [webp quality]
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const req = createRequire(process.cwd() + '/');
const load = (name) => import(pathToFileURL(req.resolve(name)).href).then((m) => m.default?.NodeIO || m.default?.draco ? m.default : m);
const { NodeIO } = await load('@gltf-transform/core');
const { ALL_EXTENSIONS } = await load('@gltf-transform/extensions');
const { draco, prune, textureCompress } = await load('@gltf-transform/functions');
const draco3d = req('draco3dgltf');
const sharp = req('sharp');

const [, , input, output, quality = '80'] = process.argv;
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({
  'draco3d.encoder': await draco3d.createEncoderModule(),
  'draco3d.decoder': await draco3d.createDecoderModule(),
});
const doc = await io.read(input);
const count = () => doc.getRoot().listMeshes().flatMap((m) => m.listPrimitives()).reduce((n, p) => n + p.getIndices().getCount() / 3, 0);
const before = count();
await doc.transform(prune(), textureCompress({ encoder: sharp, targetFormat: 'webp', quality: Number(quality) }), draco({ quantizePosition: 14, quantizeTexcoord: 14 }));
if (count() !== before) throw new Error(`triangle count changed: ${before} -> ${count()}`);
await io.write(output, doc);
console.log(`${before} triangles kept`);
