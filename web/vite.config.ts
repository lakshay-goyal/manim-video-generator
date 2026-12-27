import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': '/src' } },
  server: {
    port: 5420,
    // The host stays the one in the address bar: signing in returns to it.
    proxy: { '/api': { target: process.env.API_URL ?? 'http://127.0.0.1:8420', changeOrigin: false } },
  },
});
