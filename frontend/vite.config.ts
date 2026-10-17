/// <reference types="vitest/config" />
import path from 'node:path';
import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const backend = process.env.SAM_API_URL ?? 'http://127.0.0.1:8765';

export default defineConfig({
  // Project Pages path: calebfbyker-lab.github.io/sovereign-agent-model/
  base: '/sovereign-agent-model/',
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, 'src') } },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: backend, changeOrigin: false },
      '/events': { target: backend, changeOrigin: false },
    },
  },
  build: { sourcemap: true, outDir: 'dist' },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
  },
});
