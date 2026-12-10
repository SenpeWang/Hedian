import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const backend = env.VITE_BACKEND || 'http://localhost:5002'

  return {
    plugins: [vue()],
    server: {
      proxy: {
        '/start': backend,
        '/data': backend,
        '/audio': backend,
        '/status': backend,
        '/api': backend,
      },
    },
    build: {
      outDir: 'dist',
      emptyOutDir: true,
    },
  }
})
