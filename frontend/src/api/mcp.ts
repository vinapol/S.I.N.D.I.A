// Serveurs MCP — liste et sonde. L'ajout et la suppression se font dans mcp_servers.json.

export type McpServer = {
  name: string;
  commande: string[];
  url: string | null;
  env: Record<string, string>;
  timeout: number | null;
};

export type McpTools = {
  ok: boolean;
  name: string;
  tools: { name: string; description: string }[];
};

async function detail(res: Response, fallback: string): Promise<never> {
  let msg = fallback;
  try {
    const data = await res.json();
    if (data?.detail) msg = String(data.detail);
  } catch {
    /* détail indisponible */
  }
  throw new Error(msg);
}

export async function listMcpServers(): Promise<McpServer[]> {
  const res = await fetch("/mcp/servers");
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  return data?.servers ?? [];
}

export async function probeMcpServer(name: string): Promise<McpTools> {
  const res = await fetch(`/mcp/servers/${encodeURIComponent(name)}/tools`);
  if (!res.ok) await detail(res, "serveur injoignable");
  return res.json();
}
