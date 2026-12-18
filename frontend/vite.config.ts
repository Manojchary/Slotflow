import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    // The browser calls /api on this origin, so local development needs no CORS setup.
    proxy: { '/api': process.env.API_PROXY_TARGET ?? 'http://localhost:8000' },
    // File events do not cross from a Windows folder into a container, so poll there.
    watch: { usePolling: process.env.VITE_USE_POLLING === 'true' },
  },
  // The production build, served for browser tests. It uses the same proxy.
  preview: {
    port: 5173,
    strictPort: true,
    // The same rules that CloudFront sends, so that browser tests notice if they block something.
    headers: {
      'Content-Security-Policy': readFileSync('content-security-policy.txt', 'utf8').trim(),
    },
  },
  test: {
    include: ['src/**/*.test.{ts,tsx}'],
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
  },
})
