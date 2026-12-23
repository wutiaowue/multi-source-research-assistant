import { defineConfig, loadEnv } from 'vite'
import { compactStyles } from './build/compact-styles.ts'

export default defineConfig(({ command, mode }) => {
  const port = loadEnv(mode, '.', 'RESEARCH_').RESEARCH_BACKEND_PORT || '8000'
  return {
    ...(command === 'build' ? compactStyles() : {}),
    base: mode === 'demo' ? './' : '/',
    server: {
      host: '127.0.0.1',
      proxy: {
        '/api': { target: `http://127.0.0.1:${port}`, changeOrigin: false },
        '/ws': { target: `ws://127.0.0.1:${port}`, ws: true },
      },
    },
  }
})
