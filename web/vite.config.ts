import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 开发:vite dev(5173) 把 /api、/ws 代理到 FastAPI(8080)。
// 交付:build 产物输出到 gaze/server/static,由 FastAPI 同源 serve。
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://localhost:8080',
      '/ws': { target: 'ws://localhost:8080', ws: true },
    },
  },
  build: {
    outDir: '../gaze/server/static',
    emptyOutDir: true,
  },
})
