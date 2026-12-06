/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

declare const process: { env: Record<string, string | undefined> } // Node global (no @types/node)

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // FSM_API_URL points the proxy at an API on another port (e.g. http://localhost:8020).
    proxy: { '/api': process.env.FSM_API_URL ?? 'http://localhost:8000' },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    globals: true,
    css: false,
  },
})
