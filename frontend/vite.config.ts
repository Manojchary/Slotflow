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
  test: {
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
  },
})
