import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

declare const process: { env: Record<string, string | undefined> };

// Ports/URLs pilotés par le Makefile : BACKEND_URL + FRONTEND_PORT.
// strictPort : le port reste 5175, seule origine Vite autorisée par défaut.
// Un lancement sur 5176 exige BACKEND_CORS_DEV=1 côté API.
const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const frontendPort = Number(process.env.FRONTEND_PORT ?? 5175);
// I1 : loopback par défaut (pas d'écoute LAN). Opt-in : FRONTEND_HOST=0.0.0.0
const frontendHost = process.env.FRONTEND_HOST?.trim() || "127.0.0.1";

/** Proxy durable : évite les 502 brefs (restart backend / Gmail lent). */
const proxyOpts = {
  target: backendUrl,
  changeOrigin: true,
  timeout: 180_000,
  proxyTimeout: 180_000,
  configure: (proxy: {
    on: (ev: string, fn: (...args: unknown[]) => void) => void;
  }) => {
    proxy.on("error", (err: unknown, _req: unknown, res: unknown) => {
      const r = res as {
        writeHead?: (code: number, h: Record<string, string>) => void;
        end?: (b: string) => void;
        headersSent?: boolean;
      } | undefined;
      const msg = err instanceof Error ? err.message : String(err);
      if (r && !r.headersSent && r.writeHead && r.end) {
        r.writeHead(502, { "Content-Type": "application/json" });
        r.end(
          JSON.stringify({
            ok: false,
            error: "backend_unavailable",
            detail: msg,
          }),
        );
      }
    });
  },
};

export default defineConfig({
  plugins: [react()],
  // Tauri attend Vite sur le port figé ; évite clearScreen qui masque les logs Rust.
  clearScreen: false,
  server: {
    host: frontendHost,
    port: frontendPort,
    strictPort: true,
    proxy: {
      "/chat": { ...proxyOpts },
      "/health": { ...proxyOpts, timeout: 10_000, proxyTimeout: 10_000 },
      "/documents": { ...proxyOpts },
      "/invoices": { ...proxyOpts },
      "/prestations": { ...proxyOpts },
      "/media": { ...proxyOpts },
      "/tools": { ...proxyOpts },
      // Assets vision sous /vision-models (éviter /mediapipe : collision préfixe /mcp).
      "/mcp": { ...proxyOpts },
      "/system": { ...proxyOpts },
      "/perception": { ...proxyOpts },
      "/causality": { ...proxyOpts },
      "/tts": { ...proxyOpts },
      "/sessions": { ...proxyOpts },
      "/memory": { ...proxyOpts },
      "/exploration": { ...proxyOpts },
      "/world": { ...proxyOpts },
      "/files": { ...proxyOpts },
      "/assist": { ...proxyOpts },
      "/cad": { ...proxyOpts },
      "/auth": { ...proxyOpts },
      "/llm": { ...proxyOpts },
      // Ancres strictes : évite de capturer /selfie, /ideas, etc. (clé ^ = RegExp Vite)
      "^/(self|ide|lexicons)(/|$)": { ...proxyOpts },
      // Chat code (Ollama 7b CPU) : souvent > 2–3 min
      "/code": { ...proxyOpts, timeout: 360_000, proxyTimeout: 360_000 },
    },
  },
});
