import { resolve } from 'node:path';
import { defineConfig } from 'vite';
import release from './src/release.json' with { type: 'json' };

// {{release.x}} in any HTML page becomes that value from src/release.json, so no page carries its own version text.
const releaseText = {
  name: 'release-text',
  transformIndexHtml: (html) => html.replace(/\{\{release\.(\w+)\}\}/g, (_, key) => {
    if (!(key in release)) throw new Error(`Unknown release field: ${key}`);
    return release[key];
  }),
};

export default defineConfig({
  base: '/posEye/',
  plugins: [releaseText],
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
    rollupOptions: {
      input: {
        main: resolve(__dirname, 'index.html'),
        pipeline: resolve(__dirname, 'pipeline/index.html'),
        viewer: resolve(__dirname, 'viewer/index.html'),
        architecture: resolve(__dirname, 'architecture/index.html'),
        docs: resolve(__dirname, 'docs/index.html'),
        faq: resolve(__dirname, 'faq/index.html'),
        download: resolve(__dirname, 'download/index.html'),
        contact: resolve(__dirname, 'contact/index.html'),
        notFound: resolve(__dirname, '404.html'),
      },
      output: {
        manualChunks: {
          three: ['three'],
        },
      },
    },
  },
});
