/**
 * Vite config for multi-pod local testing.
 *
 * Starts from frontend/test-k8s/ as root, serves test-k8s/index.html which
 * loads the multipod App wrapper (with PodSwitcher bar).
 *
 * Adds per-pod proxy routes:
 *   /pod1/a2a → localhost:5001
 *   /pod2/a2a → localhost:5002
 *   /pod3/a2a → localhost:5003
 *
 * Usage (from frontend/ directory):
 *   npx vite --config test-k8s/vite.config.multipod.js
 */
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'
import { fileURLToPath } from 'url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const frontendRoot = path.resolve(__dirname, '..')

const NUM_PODS = parseInt(process.env.NUM_PODS || '3', 10)
const START_PORT = parseInt(process.env.START_PORT || '5001', 10)

function buildPodProxies(numPods, startPort) {
  const proxies = {}

  for (let i = 1; i <= numPods; i++) {
    const port = startPort + i - 1
    const prefix = `/pod${i}`
    const target = `http://localhost:${port}`

    proxies[`${prefix}/.well-known`] = {
      target,
      changeOrigin: true,
      rewrite: (p) => p.replace(new RegExp(`^${prefix}`), ''),
    }

    proxies[`${prefix}/a2a`] = {
      target,
      changeOrigin: true,
      rewrite: (p) => p.replace(new RegExp(`^${prefix}/a2a`), ''),
    }

    proxies[`${prefix}/observer`] = {
      target,
      changeOrigin: true,
      rewrite: (p) => p.replace(new RegExp(`^${prefix}`), ''),
    }

    proxies[`${prefix}/health`] = {
      target,
      changeOrigin: true,
      rewrite: (p) => p.replace(new RegExp(`^${prefix}`), ''),
    }
  }

  return proxies
}

export default defineConfig({
  plugins: [react()],
  // Root is the test-k8s directory (serves test-k8s/index.html)
  root: __dirname,
  // Resolve imports from the parent frontend/src directory
  resolve: {
    alias: {
      '@src': path.resolve(frontendRoot, 'src'),
    },
  },
  server: {
    port: 3000,
    proxy: {
      // Base local proxy — goes to load balancer on port 5000
      '/.well-known': {
        target: 'http://localhost:5000',
        changeOrigin: true,
      },
      '/a2a': {
        target: 'http://localhost:5000',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/a2a/, ''),
      },
      '/observer': {
        target: 'http://localhost:5000',
        changeOrigin: true,
      },
      // Remote proxy (same as production vite.config.js)
      '/remote/.well-known': {
        target: 'https://treasury-finance-agent-v1.edcb969.stage.kyma.ondemand.com',
        changeOrigin: true,
        secure: true,
        rewrite: (p) => p.replace(/^\/remote/, ''),
      },
      '/remote/a2a': {
        target: 'https://treasury-finance-agent-v1.edcb969.stage.kyma.ondemand.com',
        changeOrigin: true,
        secure: true,
        rewrite: (p) => p.replace(/^\/remote\/a2a/, ''),
      },
      '/remote/observer': {
        target: 'https://treasury-finance-agent-v1.edcb969.stage.kyma.ondemand.com',
        changeOrigin: true,
        secure: true,
        rewrite: (p) => p.replace(/^\/remote/, ''),
      },
      // Per-pod proxies for direct targeting via PodSwitcher
      ...buildPodProxies(NUM_PODS, START_PORT),
    },
  },
})
