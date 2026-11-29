import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// /api はバックエンドへ中継する。Docker Compose ではサービス名、ローカルでは localhost を指す
const apiProxyTarget = process.env.API_PROXY_TARGET ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: { '/api': apiProxyTarget },
  },
})
