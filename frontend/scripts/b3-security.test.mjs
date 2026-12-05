import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { register } from "node:module";
import { test } from "node:test";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

await register("./ts-ext.mjs", import.meta.url);

const frontend = dirname(dirname(fileURLToPath(import.meta.url)));

function readJson(rel) {
  return JSON.parse(readFileSync(join(frontend, rel), "utf8"));
}

test("CSP Tauri couvre le backend local, wasm, workers, blob et mediastream", () => {
  const conf = readJson("src-tauri/tauri.conf.json");
  const csp = conf.app.security.csp;
  assert.equal(typeof csp, "object");
  assert.ok(csp);
  assert.notEqual(csp, null);

  const all = Object.values(csp).join("\n");
  assert.match(csp["script-src"], /'wasm-unsafe-eval'/);
  assert.match(csp["script-src"], /blob:/);
  assert.doesNotMatch(csp["script-src"], /(?<![\w-])'unsafe-eval'/);
  assert.doesNotMatch(all, /jsdelivr/);
  assert.match(csp["script-src"], /'self'/);
  assert.match(csp["worker-src"], /blob:/);
  assert.match(csp["media-src"], /mediastream:/);
  assert.match(csp["media-src"], /blob:/);
  assert.match(csp["img-src"], /blob:/);
  assert.match(csp["connect-src"], /ipc:/);
  assert.match(csp["connect-src"], /http:\/\/ipc\.localhost/);
  assert.match(csp["connect-src"], /http:\/\/127\.0\.0\.1:8000/);
  assert.match(csp["connect-src"], /http:\/\/localhost:8000/);
  assert.match(csp["style-src"], /fonts\.googleapis\.com/);
  assert.match(csp["font-src"], /fonts\.gstatic\.com/);
  assert.match(csp["default-src"], /asset:/);
});

test("le scope fs ne couvre plus le dossier personnel", () => {
  const cap = readJson("src-tauri/capabilities/default.json");
  const blob = JSON.stringify(cap);
  assert.deepEqual(cap.permissions, ["core:default", "dialog:default", "fs:default"]);
  assert.doesNotMatch(blob, /\$HOME/);
  assert.doesNotMatch(blob, /\$DOCUMENT/);
  assert.doesNotMatch(blob, /\$DOWNLOAD/);
  assert.doesNotMatch(blob, /\$DESKTOP/);
  assert.doesNotMatch(blob, /fs:allow-write-file/);
  assert.doesNotMatch(blob, /fs:scope/);
});

test("le login desktop n'écrit pas le jeton et envoie le cookie", async () => {
  const authSrc = readFileSync(join(frontend, "src/api/auth.ts"), "utf8");
  const httpSrc = readFileSync(join(frontend, "src/lib/httpAuth.ts"), "utf8");
  assert.doesNotMatch(authSrc, /localStorage\.setItem/);
  assert.match(authSrc, /localStorage\.removeItem/);
  assert.doesNotMatch(httpSrc, /localStorage/);
  assert.doesNotMatch(httpSrc, /Authorization/);
  assert.match(httpSrc, /X-SINDIA-Request/);

  const store = new Map();
  store.set("sindia_token", "ancien-jeton");
  globalThis.localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => {
      store.set(k, v);
    },
    removeItem: (k) => {
      store.delete(k);
    },
  };
  globalThis.window = globalThis;

  const calls = [];
  let mode = "login";
  globalThis.fetch = async (input, init) => {
    calls.push({ input: String(input), init });
    if (mode === "login") {
      return new Response(
        JSON.stringify({
          ok: true,
          user_id: "moise",
          token: "sekret-ne-pas-stocker",
          expires_in: 99,
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    }
    if (mode === "me") {
      return new Response(JSON.stringify({ ok: true, user_id: "moise" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ ok: false }), { status: 401 });
  };

  const auth = await import("../src/api/auth.ts");
  assert.equal(store.has("sindia_token"), false);

  const http = await import("../src/lib/httpAuth.ts");
  http.installAuthFetch();

  const res = await auth.login("moise", "secret123");
  assert.equal(res.ok, true);
  assert.equal(res.user_id, "moise");
  assert.equal("token" in res, false);
  assert.equal(store.has("sindia_token"), false);

  const loginCall = calls.find((c) => c.input.includes("/auth/login"));
  assert.ok(loginCall);
  assert.equal(loginCall.init.credentials, "include");
  assert.equal(new Headers(loginCall.init.headers).has("Authorization"), false);
  assert.equal(new Headers(loginCall.init.headers).get("X-SINDIA-Request"), "1");

  store.set("sindia_token", "repose-par-un-script");
  mode = "me";
  const me = await auth.fetchMe();
  assert.equal(me.user_id, "moise");
  const meCall = calls.find((c) => c.input.includes("/auth/me"));
  assert.equal(meCall.init.credentials, "include");
  assert.equal(new Headers(meCall.init.headers).has("Authorization"), false);

  let kicked = 0;
  http.onAuthRequired(() => {
    kicked += 1;
  });
  mode = "denied";
  const denied = await globalThis.fetch("/memory/facts");
  assert.equal(denied.status, 401);
  assert.equal(kicked, 1);
  assert.equal(store.has("sindia_token"), false);

  mode = "me";
  await auth.logout();
  const out = calls.find((c) => c.input.includes("/auth/logout"));
  assert.equal(out.init.method, "POST");
  assert.equal(out.init.credentials, "include");
  assert.equal(new Headers(out.init.headers).get("X-SINDIA-Request"), "1");
});
