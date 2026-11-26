/** Patch fetch : credentials + Bearer + détection 401. */

import { getStoredToken, setStoredToken } from "../api/auth";

type AuthListener = () => void;
const listeners = new Set<AuthListener>();

export function onAuthRequired(fn: AuthListener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function emitAuthRequired() {
  setStoredToken(null);
  listeners.forEach((fn) => fn());
}

export function installAuthFetch() {
  if (typeof window === "undefined") return;
  const w = window as Window & { __sindiaAuthFetch?: boolean };
  if (w.__sindiaAuthFetch) return;
  w.__sindiaAuthFetch = true;

  const original = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const headers = new Headers(init.headers || undefined);
    const tok = getStoredToken();
    if (tok && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${tok}`);
    }
    const next: RequestInit = {
      ...init,
      headers,
      credentials: init.credentials ?? "include",
    };
    const res = await original(input, next);
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const isAuthPath =
      url.includes("/auth/login") ||
      url.includes("/auth/status") ||
      url.includes("/auth/logout");
    if (res.status === 401 && !isAuthPath) {
      emitAuthRequired();
    }
    return res;
  };
}
