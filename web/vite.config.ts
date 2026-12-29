import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';

// Dev: run the API on :8000 with PODPOD_PUBLIC_URL=http://localhost:5173, so OIDC redirects
// and the Origin check use the Vite origin, and Vite proxies the server routes to it.
const api = 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [svelte()],
  server: {
    proxy: { '/api': api, '/auth': api, '/healthz': api },
  },
  build: { sourcemap: true },
});
