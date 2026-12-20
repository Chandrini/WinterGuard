import { fileURLToPath } from 'node:url';
import { defineConfig, type ProxyOptions } from 'vite';

// Development-only same-origin proxy to the local backend (backend/dev_server.py).
// From docs/frontend-development.md (backend-phase-3 @473d377). The session token lives only in
// this Node process (env WG_DEV_TOKEN). Never VITE_-prefixed, never `define`d, never sent to the
// browser, never logged. Never proxies the control port 8767. Not used by build or preview.
export default defineConfig(({ command, mode, isPreview }) => {
  const enabled = command === 'serve' && mode === 'development' && !isPreview;
  const proxy: Record<string, ProxyOptions> = {};
  if (enabled) {
    const target = process.env.WG_DEV_TARGET;
    const token = process.env.WG_DEV_TOKEN;
    if (target && target !== 'lab' && target !== 'archive') {
      throw new Error('Unknown development target');
    }
    if (target && !token) throw new Error('No development session');
    if (target && token) {
      const host = '127.0.0.1:5173';
      proxy['^/api/v[12]/'] = {
        target: target === 'lab' ? 'http://127.0.0.1:8765' : 'http://127.0.0.1:8766',
        changeOrigin: true,
        followRedirects: false,
        rewrite: path => path.replace(/^\/api/, ''),
        bypass(req) {
          // No cross-site requests or ambient user-provided credentials.
          const origin = req.headers.origin;
          if (req.headers.host !== host || req.headers.authorization ||
              req.headers['sec-fetch-site'] !== 'same-origin' ||
              (origin && origin !== `http://${host}`) ||
              (req.method !== 'GET' && req.method !== 'POST') ||
              (req.method === 'POST' && origin !== `http://${host}`)) return false;
        },
        configure(server) {
          server.on('proxyReq', upstream => {
            upstream.removeHeader('cookie');
            upstream.setHeader('Authorization', `Bearer ${token}`);
          });
        },
      };
    }
  }
  return {
    server: {
      host: '127.0.0.1', port: 5173, strictPort: true, cors: false, proxy,
      fs: {
        allow: [
          fileURLToPath(new URL('./', import.meta.url)),
          fileURLToPath(new URL('../physics/network/facility.synthetic.json', import.meta.url)),
        ],
      },
    },
  };
});
