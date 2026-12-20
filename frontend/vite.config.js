import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

function collectStaticFiles(dir, rootDir) {
  const found = [];
  if (!fs.existsSync(dir)) return found;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      found.push(...collectStaticFiles(full, rootDir));
    } else if (entry.name !== 'sw.js') {
      const rel = `/${path.relative(rootDir, full).replace(/\\/g, '/')}`;
      if (/\.(js|css|html|svg|png|webmanifest|woff2|ico)$/i.test(entry.name)) {
        found.push(rel);
      }
    }
  }
  return found;
}

function injectSwPrecachePlugin() {
  return {
    name: 'recoveriq-sw-precache',
    apply: 'build',
    writeBundle(options) {
      const outDir = options.dir ? path.resolve(options.dir) : path.resolve('dist');
      const swPath = path.join(outDir, 'sw.js');
      if (!fs.existsSync(swPath)) return;
      const assets = Array.from(new Set(['/', ...collectStaticFiles(outDir, outDir)])).sort();
      const version = crypto
        .createHash('sha256')
        .update(assets.join('|'))
        .digest('hex')
        .slice(0, 10);
      const source = fs
        .readFileSync(swPath, 'utf8')
        .replace('__CACHE_VERSION__', version)
        .replace('__PRECACHE_URLS__', JSON.stringify(assets));
      fs.writeFileSync(swPath, source, 'utf8');
    },
  };
}

export default defineConfig({
  plugins: [react(), injectSwPrecachePlugin()],
  server: {
    port: 5173,
    strictPort: true,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: './src/test/setup.js',
    css: true,
  },
});
