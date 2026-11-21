import { useEffect, useState } from "react";
import { listTools, setToolEnabled, type ToolInfo } from "../../api/tools";
import { AnchoredPanel } from "../AnchoredPanel/AnchoredPanel";
import "./ToolsPanel.css";

export function ToolsPanel() {
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<string | null>(null);

  function load() {
    setError("");
    listTools()
      .then(setTools)
      .catch(() => setError("outils indisponibles"));
  }

  useEffect(load, []);
  useEffect(() => {
    if (open) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  async function toggle(tool: ToolInfo) {
    setBusy(tool.name);
    try {
      setTools(await setToolEnabled(tool.name, !tool.enabled));
    } catch {
      setError("bascule impossible");
    } finally {
      setBusy(null);
    }
  }

  const nOn = tools.filter((t) => t.enabled).length;
  return (
    <section className="tools-panel">
      <button
        type="button"
        className="panel-trigger"
        aria-expanded={open}
        onClick={() => setOpen(true)}
      >
        Outils · {nOn}/{tools.length}
      </button>
      {open ? (
        <AnchoredPanel title="Outils" onClose={() => setOpen(false)}>
          <ul className="tools-list">
            {tools.map((t) => (
              <li key={t.name} className={`tool-row${t.enabled ? " on" : ""}`}>
                <button
                  type="button"
                  className="tool-name"
                  title={t.description}
                  onClick={() => toggle(t)}
                  disabled={busy === t.name}
                >
                  <span className={`tool-switch${t.enabled ? " on" : ""}`} aria-hidden="true" />
                  <span className="tool-label">{t.name}</span>
                </button>
              </li>
            ))}
          </ul>
          {error ? <p className="tools-error">{error}</p> : null}
        </AnchoredPanel>
      ) : null}
    </section>
  );
}
