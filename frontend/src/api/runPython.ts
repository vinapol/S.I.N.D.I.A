import { DEFAULT_USER_ID } from "../lib/identity";
export type RunPythonResult = {
  ok: boolean;
  verdict?: string;
  stdout?: string;
  stderr?: string;
  error?: string;
  hint?: string;
  path?: string;
  duration_ms?: number;
  returncode?: number;
  code?: string;
};

export async function runPython(
  code: string,
  opts: { user_id?: string; timeout_s?: number; path?: string } = {},
): Promise<RunPythonResult> {
  const res = await fetch("/tools/run_python", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      code: code || "",
      path: opts.path || null,
      user_id: opts.user_id ?? DEFAULT_USER_ID,
      timeout_s: opts.timeout_s,
    }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
