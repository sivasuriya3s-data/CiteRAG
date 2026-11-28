import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In dev, /api is proxied to the backend so the browser stays same-origin (cookies + CSRF work unchanged).
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": { target: "http://localhost:8000", changeOrigin: false } } },
  build: { sourcemap: false, target: "es2022" },
  test: { environment: "node" },
});
