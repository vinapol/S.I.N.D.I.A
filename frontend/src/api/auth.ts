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

const TOKEN_KEY = "sindia_token";

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore */
  }
}

export async function fetchAuthStatus(): Promise<AuthStatus> {
  const res = await fetch("/auth/status", { credentials: "include" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function fetchMe(): Promise<AuthUser & { ok: boolean; auth_disabled?: boolean }> {
  const headers: Record<string, string> = {};
  const tok = getStoredToken();
  if (tok) headers.Authorization = `Bearer ${tok}`;
  const res = await fetch("/auth/me", { credentials: "include", headers });
  if (res.status === 401) throw new Error("unauthorized");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function login(
  userId: string,
  password: string,
): Promise<{ ok: boolean; user_id: string; token?: string; error?: string }> {
  const res = await fetch("/auth/login", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, password }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    return {
      ok: false,
      user_id: userId,
      error: data.detail || data.error || `HTTP ${res.status}`,
    };
  }
  if (data.token) setStoredToken(data.token);
  return data;
}

export async function logout(): Promise<void> {
  setStoredToken(null);
  await fetch("/auth/logout", { method: "POST", credentials: "include" }).catch(
    () => null,
  );
}
