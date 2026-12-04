/** Patch fetch : cookie de session (credentials) + détection 401.
 *  Le jeton n'est pas relu depuis le Web Storage : seul le cookie HttpOnly
 *  voyage, et un script de la page ne peut pas le lire.
 */

import { purgeLegacyAuthToken } from "../api/auth";

type AuthListener = () => void;
const listeners = new Set<AuthListener>();

export function onAuthRequired(fn: AuthListener): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function emitAuthRequired() {
  purgeLegacyAuthToken();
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
