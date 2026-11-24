import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

declare const process: { env: Record<string, string | undefined> };

// Ports/URLs pilotés par le Makefile : BACKEND_URL + FRONTEND_PORT.
// strictPort : jamais de dérive vers +1 (les CORS/API pointent sur 5175/5176).
const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const frontendPort = Number(process.env.FRONTEND_PORT ?? 5175);

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: frontendPort,
    strictPort: true,
    proxy: {
      "/chat": { target: backendUrl, changeOrigin: true },
      "/health": { target: backendUrl, changeOrigin: true },
      "/documents": { target: backendUrl, changeOrigin: true },
      "/tools": { target: backendUrl, changeOrigin: true },
      "/mcp": { target: backendUrl, changeOrigin: true },
      "/system": { target: backendUrl, changeOrigin: true },
      "/perception": { target: backendUrl, changeOrigin: true },
      "/causality": { target: backendUrl, changeOrigin: true },
      "/tts": { target: backendUrl, changeOrigin: true },
      "/sessions": { target: backendUrl, changeOrigin: true },
      "/memory": { target: backendUrl, changeOrigin: true },
      "/exploration": { target: backendUrl, changeOrigin: true },
      "/world": { target: backendUrl, changeOrigin: true },
      "/files": { target: backendUrl, changeOrigin: true },
      "/assist": { target: backendUrl, changeOrigin: true },
    },
  },
});
