import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// API proxy target: localhost in local dev, the `api` service inside docker compose.
const apiTarget = process.env.VITE_API_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { host: true, port: 5173, proxy: { "/api": { target: apiTarget, changeOrigin: true } } },
  preview: { host: true, port: 5173, proxy: { "/api": { target: apiTarget, changeOrigin: true } } },
});
