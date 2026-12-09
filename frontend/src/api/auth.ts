export type AuthStatus = {
  ok: boolean;
  enabled: boolean;
  users: number;
  needs_bootstrap?: boolean;
  bootstrap_user?: string | null;
};

export type AuthUser = {
  user_id: string;
  display_name?: string;
};

/**
 * Ancien stockage du jeton Bearer. Tout script injecté pouvait le lire.
 * La session desktop est le cookie HttpOnly posé par POST /auth/login
 * (SameSite=lax, durée = TTL du jeton). On ne fait qu'effacer la clé héritée.
 */
const LEGACY_TOKEN_KEY = "sindia_token";

export function purgeLegacyAuthToken(): void {
  try {
    localStorage.removeItem(LEGACY_TOKEN_KEY);
  } catch {
    /* storage indisponible (mode privé, tests) */
  }
}

purgeLegacyAuthToken();

const AUTH_TIMEOUT_MS = 8_000;

function authSignal(): AbortSignal {
  return AbortSignal.timeout(AUTH_TIMEOUT_MS);
}

export async function fetchAuthStatus(): Promise<AuthStatus> {
  const res = await fetch("/auth/status", {
    credentials: "include",
    signal: authSignal(),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fetchMe(): Promise<AuthUser & { ok: boolean; auth_disabled?: boolean }> {
  const res = await fetch("/auth/me", {
    credentials: "include",
    signal: authSignal(),
  });
  if (res.status === 401) throw new Error("unauthorized");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function login(
  userId: string,
  password: string,
): Promise<{ ok: boolean; user_id: string; error?: string }> {
  const res = await fetch("/auth/login", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, password }),
  });
  const data = (await res.json().catch(() => ({}))) as {
    ok?: boolean;
    user_id?: string;
    detail?: unknown;
    error?: unknown;
    token?: unknown;
  };
  // `token` reste dans le JSON pour le client mobile (Bearer en mémoire).
  // Le desktop l'oublie tout de suite : la session est le cookie HttpOnly.
  delete data.token;
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "";
    const error = typeof data.error === "string" ? data.error : "";
    return {
      ok: false,
      user_id: userId,
      error: detail || error || `HTTP ${res.status}`,
    };
  }
  purgeLegacyAuthToken();
  return {
    ok: data.ok !== false,
    user_id: typeof data.user_id === "string" && data.user_id ? data.user_id : userId,
  };
}

export async function logout(): Promise<void> {
  purgeLegacyAuthToken();
  await fetch("/auth/logout", { method: "POST", credentials: "include" }).catch(
    () => null,
  );
}
