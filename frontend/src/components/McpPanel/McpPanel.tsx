import { useEffect, useState } from "react";
import { listMcpServers, probeMcpServer, type McpServer } from "../../api/mcp";
import { AnchoredPanel } from "../AnchoredPanel/AnchoredPanel";
import "./McpPanel.css";

export function McpPanel() {
  const [open, setOpen] = useState(false);
  const [servers, setServers] = useState<McpServer[]>([]);
  const [error, setError] = useState("");

  // Outils découverts par serveur : name → liste ou message d'erreur
  const [probed, setProbed] = useState<Record<string, string>>({});

  function refresh() {
    setError("");
    listMcpServers()
      .then(setServers)
      .catch(() => setError("serveurs MCP indisponibles"));
  }

  useEffect(refresh, []);
  useEffect(() => {
    if (open) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  async function probe(s: McpServer) {
    const key = s.name;
    setProbed((p) => ({ ...p, [key]: "…" }));
    try {
      const r = await probeMcpServer(key);
      setProbed((p) => ({
        ...p,
        [key]: r.tools.length ? r.tools.map((t) => t.name).join(", ") : "aucun outil",
      }));
    } catch (e) {
      setProbed((p) => ({ ...p, [key]: e instanceof Error ? e.message : "échec" }));
    }
  }

  return (
    <section className="mcp-panel">
      <button
        type="button"
        className="panel-trigger"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        MCP · {servers.length}
      </button>
      {open ? (
        <AnchoredPanel title="Serveurs MCP" onClose={() => setOpen(false)}>
          <ul className="tools-list">
            {servers.map((s) => (
              <li key={s.name} className="mcp-row">
                <button
                  type="button"
                  className="tool-name"
                  title={s.url ?? s.commande.join(" ")}
                  onClick={() => probe(s)}
                >
                  <span className="tool-label">{s.name}</span>
                </button>
                {probed[s.name] ? (
                  <p className="mcp-tools" title={probed[s.name]}>
                    {probed[s.name]}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
          <p className="mcp-tools">
            Déclarés dans backend/mcp_servers.json (pas via l'API).
          </p>
          {error ? <p className="tools-error">{error}</p> : null}
        </AnchoredPanel>
      ) : null}
    </section>
  );
}
