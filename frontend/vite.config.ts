import tailwindcss from '@tailwindcss/vite'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const port = loadEnv(mode, '.', 'RESEARCH_').RESEARCH_BACKEND_PORT || '8000'
  return {
    base: mode === 'demo' ? './' : '/',
    plugins: [tailwindcss()],
    server: {
      host: '127.0.0.1',
      proxy: {
        '/api': { target: `http://127.0.0.1:${port}`, changeOrigin: false },
        '/ws': { target: `ws://127.0.0.1:${port}`, ws: true },
      },
    },
  }
})
