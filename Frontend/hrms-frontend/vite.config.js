// Vite build and dev-server configuration for the HRMS React frontend.
// Connected files: .env / .env.example (API_PROXY_TARGET, PORT), package.json, src/services/apiClient.js,
// and the FastAPI backend in Attendance-portal/backend (proxied during local development).

// Import Vite helpers, the React plugin, and Node path utilities for ESM __dirname resolution
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';
import { fileURLToPath } from 'url';

// Derive __filename and __dirname since this config runs as an ES module
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

// Purpose: Build the Vite configuration dynamically based on the active mode and environment variables.
// Inputs: { mode } object provided by Vite (e.g., 'development' or 'production').
// Outputs: Vite configuration object with React plugin, module aliases, dev proxy rules, preview, and build options.
export default defineConfig(({ mode }) => {
  // Load all .env variables (including non-VITE_ keys like API_PROXY_TARGET) and pick the backend proxy target
  const env = loadEnv(mode, '.', '');
  const isServerPort = env.PORT === '8200' || process.env.PORT === '8200';
  const apiProxyTarget = env.API_PROXY_TARGET || (isServerPort ? 'http://127.0.0.1:8222' : 'http://127.0.0.1:8000');

  return {
    // Enable React JSX transform and Fast Refresh
    plugins: [react()],
    // Force a single React instance across dependencies to avoid invalid hook call errors
    resolve: {
      dedupe: ['react', 'react-dom'],
      alias: {
        'react': path.resolve(__dirname, 'node_modules/react'),
        'react-dom': path.resolve(__dirname, 'node_modules/react-dom'),
        'react/jsx-runtime': path.resolve(__dirname, 'node_modules/react/jsx-runtime'),
        'react/jsx-dev-runtime': path.resolve(__dirname, 'node_modules/react/jsx-dev-runtime'),
      },
    },
    // Local dev server settings and backend proxy routes (avoids CORS issues when VITE_API_URL is empty)
    server: {
      host: '0.0.0.0',
      port: 5173,
      open: '/login',
      proxy: {
        // Forward REST API v1 requests to FastAPI
        '/api': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        // Forward attendance endpoints
        '/attendance': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        // Forward authentication endpoints
        '/auth': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        // Forward profile endpoints
        '/profile': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        // Forward leave management endpoints
        '/leaves': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        // Forward regularization endpoints
        '/regularization': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        // Forward payroll endpoints
        '/payroll': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
        // Forward uploaded media/document requests
        '/uploads': {
          target: apiProxyTarget,
          changeOrigin: true,
        },
      },
    },
    // Production preview server settings (vite preview)
    preview: {
      host: '0.0.0.0',
      port: 4173,
    },
    // Raise bundle chunk warning threshold to fit larger UI/export libraries
    build: {
      chunkSizeWarningLimit: 2500,
    },
  };
});
