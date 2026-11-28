#!/usr/bin/env node
/**
 * beforeDevCommand Tauri : réutilise Vite si 5175 est déjà pris,
 * sinon lance `npm run dev` et reste attaché.
 */
import net from "node:net";
import { spawn } from "node:child_process";

const host = process.env.FRONTEND_HOST || "127.0.0.1";
const port = Number(process.env.FRONTEND_PORT || 5175);

function isOpen() {
  return new Promise((resolve) => {
    const s = net.connect({ host, port }, () => {
      s.end();
      resolve(true);
    });
    s.on("error", () => resolve(false));
  });
}

if (await isOpen()) {
  console.log(`[desktop] Vite déjà actif sur http://${host}:${port} — réutilisation`);
  process.exit(0);
}

console.log(`[desktop] Démarrage Vite sur http://${host}:${port}`);
const child = spawn(
  "npm",
  ["run", "dev", "--", "--host", host, "--port", String(port), "--strictPort"],
  {
    stdio: "inherit",
    env: process.env,
    shell: process.platform === "win32",
  },
);

child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  process.exit(code ?? 1);
});

for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, () => {
    child.kill(sig);
  });
}
