export type LlmMode = "chat" | "code";

export async function getLlmRuntime(): Promise<{
  ok: boolean;
  mode?: LlmMode;
  active_model?: string;
  chat_model?: string;
  code_model?: string;
  loaded?: Array<{ name: string }>;
}> {
  const res = await fetch("/llm/runtime");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

export async function setLlmMode(
  mode: LlmMode,
  warm = false,
): Promise<{
  ok: boolean;
  mode?: LlmMode;
  active_model?: string;
  unloaded?: string[];
  error?: string;
}> {
  const res = await fetch("/llm/runtime/mode", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, warm }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
