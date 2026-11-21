import { useEffect, useState } from "react";
import {
  deleteMcpServer,
  listMcpServers,
  probeMcpServer,
  saveMcpServer,
  type McpServer,
} from "../../api/mcp";
import { AnchoredPanel } from "../AnchoredPanel/AnchoredPanel";
import "./McpPanel.css";

/** Découpe la ligne de commande en respectant les guillemets. */
function splitCommand(line: string): string[] {
  const re = /"([^"]*)"|'([^']*)'|(\S+)/g;
  const parts: string[] = [];
  const m = line.matchAll(re);
  for (const g of m) parts.push(g[1] ?? g[2] ?? g[3]);
  return parts;
}

export function McpPanel() {
  const [open, setOpen] = useState(false);
  const [servers, setServers] = useState<McpServer[]>([]);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [command, setCommand] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);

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

  async function add() {
    const u = url.trim();
    const parts = splitCommand(command);
    if (!u && !parts.length) {
      setError("fournir une commande locale ou une URL http(s)");
      return;
    }
    if (u && !u.startsWith("http://") && !u.startsWith("https://")) {
      setError("l'URL doit commencer par http:// ou https://");
      return;
    }
    setBusy(true);
    try {
      await saveMcpServer({
        name: name.trim(),
        commande: u ? [] : parts,
        url: u || null,
      });
      setName("");
      setCommand("");
      setUrl("");
      setAdding(false);
      setError("");
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "ajout impossible");
    } finally {
      setBusy(false);
    }
  }

  async function remove(s: McpServer) {
    setBusy(true);
    try {
      await deleteMcpServer(s.name);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "suppression impossible");
    } finally {
      setBusy(false);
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
                <button
                  type="button"
                  className="mcp-remove"
                  aria-label={`retirer ${s.name}`}
                  title="retirer"
                  onClick={() => remove(s)}
                  disabled={busy}
                >
                  ×
                </button>
                {probed[s.name] ? (
                  <p className="mcp-tools" title={probed[s.name]}>
                    {probed[s.name]}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
          {adding ? (
            <div className="mcp-form">
              <input
                className="mcp-input"
                placeholder="nom (ex. fichiers)"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <input
                className="mcp-input"
                placeholder="URL (http://… ou https://…, serveur distant)"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
              />
              <input
                className="mcp-input"
                placeholder="commande locale (ex. npx -y …) — ignorée si URL"
                value={command}
                onChange={(e) => setCommand(e.target.value)}
              />
              <button
                type="button"
                className="mcp-save"
                onClick={add}
                disabled={busy || !name.trim() || (!url.trim() && !command.trim())}
              >
                enregistrer
              </button>
            </div>
          ) : (
            <button type="button" className="mcp-add" onClick={() => setAdding(true)}>
              + ajouter un serveur
            </button>
          )}
          {error ? <p className="tools-error">{error}</p> : null}
        </AnchoredPanel>
      ) : null}
    </section>
  );
}
