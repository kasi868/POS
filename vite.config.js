import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const backendTarget = 'http://13.211.49.118:8003'
const proxy = {
  // FastAPI runs on :8003. Proxy avoids CORS and keeps frontend calls relative.
  '/api': { target: backendTarget, changeOrigin: true },
  '/health': { target: backendTarget, changeOrigin: true },
}

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: '0.0.0.0',
    // Allow all hosts (disables Vite host blocking). Use only for development.
    allowedHosts: true,
    proxy,
  },
  preview: {
    port: 5173,
    host: '0.0.0.0',
    // The app is served in AWS via `vite preview`, so allow the load balancer host.
    allowedHosts: true,
    proxy,
  },
})
