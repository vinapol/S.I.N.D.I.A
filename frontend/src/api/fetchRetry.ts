/** Fetch avec retries sur 502/503 (backend restart / proxy). */

const DEFAULT_TIMEOUT_MS = 120_000;

export async function fetchJsonRetry(
  url: string,
  init?: RequestInit,
  retries = 4,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<Response> {
  let last: Response | null = null;
  let lastErr: unknown = null;
  for (let i = 0; i <= retries; i++) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    const upstream = init?.signal;
    if (upstream) {
      if (upstream.aborted) ctrl.abort();
      else
        upstream.addEventListener("abort", () => ctrl.abort(), { once: true });
    }
    try {
      last = await fetch(url, { ...init, signal: ctrl.signal });
      clearTimeout(timer);
      if (last.status !== 502 && last.status !== 503) return last;
    } catch (e) {
      clearTimeout(timer);
      lastErr = e;
      last = null;
    }
    await new Promise((r) => setTimeout(r, 350 * (i + 1) ** 2));
  }
  if (last) return last;
  const err = lastErr;
  if (err instanceof DOMException && err.name === "AbortError") {
    throw new Error("Délai dépassé — le backend met trop longtemps à répondre");
  }
  if (err instanceof TypeError) {
    throw new Error("Backend injoignable (réessaie dans un instant)");
  }
  throw err instanceof Error
    ? err
    : new Error("Backend injoignable (réessaie dans un instant)");
}

export function httpErrorMessage(res: Response): string {
  if (res.status === 502 || res.status === 503) {
    return "Backend indisponible un instant — nouvel essai automatique…";
  }
  return `HTTP ${res.status}`;
}
