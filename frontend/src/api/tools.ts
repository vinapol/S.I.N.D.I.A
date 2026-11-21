// Tools SINDIA — liste + activation/désactivation (persistée côté backend).

export type ToolInfo = {
  name: string;
  description: string;
  enabled: boolean;
};

export async function listTools(): Promise<ToolInfo[]> {
  const res = await fetch("/tools");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  return data?.tools ?? [];
}

export async function setToolEnabled(name: string, enabled: boolean): Promise<ToolInfo[]> {
  const res = await fetch(`/tools/${encodeURIComponent(name)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return listTools();
}
