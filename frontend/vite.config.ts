import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5175,
    proxy: {
      "/chat": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/health": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/documents": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/sessions": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/memory": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
});
