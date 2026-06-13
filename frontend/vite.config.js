import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/.well-known': {
        target: 'http://localhost:5000',
        changeOrigin: true,
      },
      '/a2a': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/a2a/, ''),
      },
      '/remote/.well-known': {
        target: 'https://treasury-finance-agent-v1.edcb969.stage.kyma.ondemand.com',
        changeOrigin: true,
        secure: true,
        rewrite: (path) => path.replace(/^\/remote/, ''),
      },
      '/remote/a2a': {
        target: 'https://treasury-finance-agent-v1.edcb969.stage.kyma.ondemand.com',
        changeOrigin: true,
        secure: true,
        rewrite: (path) => path.replace(/^\/remote\/a2a/, ''),
      },
      '/observer': {
        target: 'http://localhost:5000',
        changeOrigin: true,
      },
      '/remote/observer': {
        target: 'https://treasury-finance-agent-v1.edcb969.stage.kyma.ondemand.com',
        changeOrigin: true,
        secure: true,
        rewrite: (path) => path.replace(/^\/remote/, ''),
      },
    },
  },
})
