import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { generateSW } from 'workbox-build';

const dist = fileURLToPath(new URL('../dist/', import.meta.url));
const provenance = JSON.parse(await readFile(resolve(dist, 'reference-data/sources.json'), 'utf8'));
const schemaFiles = Object.values(provenance.profiles)
  .flatMap(({ files }) => Object.values(files).map(({ path }) => 'reference-data/' + path));
const requiredFiles = [
  'index.html',
  'reference/index.html',
  'reference-data/index.json',
  'reference-data/sources.json',
  'fonts/JetBrainsMono-Regular.ttf',
  'manifest.webmanifest',
  'icons/ooxml-192.png',
  'icons/ooxml-512.png',
  ...new Set(schemaFiles),
];

const { count, warnings } = await generateSW({
  globDirectory: dist,
  swDest: resolve(dist, 'sw.js'),
  globPatterns: [...requiredFiles, 'assets/*.{css,js}'],
  maximumFileSizeToCacheInBytes: 32 * 1024 * 1024,
  inlineWorkboxRuntime: true,
  sourcemap: false,
  cleanupOutdatedCaches: true,
  clientsClaim: true,
  skipWaiting: false,
  manifestTransforms: [async (manifest) => {
    const urls = new Set(manifest.map(({ url }) => url));
    const missing = requiredFiles.filter((url) => !urls.has(url));
    if (missing.length) throw new Error(`Missing offline resources: ${missing.join(', ')}`);

    manifest.sort((a, b) => a.url.localeCompare(b.url, 'en'));
    const withIntegrity = await Promise.all(manifest.map(async (entry) => {
      const bytes = await readFile(resolve(dist, entry.url));
      const digest = createHash('sha256').update(bytes).digest('base64');
      return { ...entry, integrity: `sha256-${digest}` };
    }));
    return { manifest: withIntegrity };
  }],
});

if (warnings.length) throw new Error(warnings.join('\n'));
console.log(`Generated sw.js with ${count} offline resources.`);
