import { useEffect, useState } from "react";
import { listMcpServers, type McpServer } from "../api/mcp";
import { getSystem, type SystemSnapshot } from "../api/system";
import { listTools, setToolEnabled, type ToolInfo } from "../api/tools";
import { isVoiceOn, setVoiceOn } from "../api/voice";
import { CausalJournal } from "../components/CausalJournal/CausalJournal";
import { ConsolidationPanel } from "../components/ConsolidationPanel/ConsolidationPanel";
import { ExplorationPanel } from "../components/ExplorationPanel/ExplorationPanel";
import { IdePanel } from "../components/IdePanel/IdePanel";
import { SelfImprovePanel } from "../components/SelfImprovePanel/SelfImprovePanel";
import { WorldPlansPanel } from "../components/WorldPlansPanel/WorldPlansPanel";
import { WorldStatePanel } from "../components/WorldStatePanel/WorldStatePanel";

type SysTab =
  | "outils"
  | "mcp"
  | "systeme"
  | "exploration"
  | "consolidation"
  | "monde"
  | "causal"
  | "ide"
  | "self";

type Props = {
  open: boolean;
  onClose: () => void;
  onLogout?: () => void;
};

const TABS: { id: SysTab; label: string }[] = [
  { id: "outils", label: "Outils" },
  { id: "mcp", label: "MCP" },
  { id: "systeme", label: "Système" },
  { id: "exploration", label: "Exploration" },
  { id: "consolidation", label: "Consolidation" },
  { id: "monde", label: "Monde" },
  { id: "causal", label: "Causal" },
  { id: "ide", label: "IDE" },
  { id: "self", label: "Self-improve" },
];

export function SysPopover({ open, onClose, onLogout }: Props) {
  const [tab, setTab] = useState<SysTab>("outils");
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [servers, setServers] = useState<McpServer[]>([]);
  const [sys, setSys] = useState<SystemSnapshot | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [voice, setVoice] = useState(isVoiceOn());
  const [backendOk, setBackendOk] = useState(false);

  useEffect(() => {
    if (!open) return;
    setError("");
    listTools()
      .then((t) => {
        setTools(t);
        setBackendOk(true);
      })
      .catch(() => {
        setError("outils indisponibles");
        setBackendOk(false);
      });
    listMcpServers()
      .then(setServers)
      .catch(() => setError((e) => e || "serveurs MCP indisponibles"));
    getSystem()
      .then((s) => {
        setSys(s);
        setBackendOk(true);
      })
      .catch(() => {
        /* snapshot optionnel */
      });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    function sync(e: Event) {
      const detail = (e as CustomEvent<boolean>).detail;
      if (typeof detail === "boolean") setVoice(detail);
      else setVoice(isVoiceOn());
    }
    window.addEventListener("sindia-voice", sync);
    return () => window.removeEventListener("sindia-voice", sync);
  }, []);

  async function toggleTool(tool: ToolInfo) {
    setBusy(tool.name);
    try {
      setTools(await setToolEnabled(tool.name, !tool.enabled));
    } catch {
      setError("bascule impossible");
    } finally {
      setBusy(null);
    }
  }

  if (!open) return null;

  const nOn = tools.filter((t) => t.enabled).length;
  const backendLabel =
    typeof window !== "undefined"
      ? window.location.origin.replace(/\/$/, "") || "proxy Vite → backend"
      : "local";

  return (
    <div
      className="popover sys-panel sys-panel-wide"
      id="sys-panel"
      role="dialog"
      aria-label="Panneau systèmes"
    >
      <div className="sys-tabs sys-tabs-wrap" role="tablist" aria-label="Sections">
        {TABS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            className="sys-tab"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="sys-body sys-body-tall">
        {tab === "outils" ? (
          <div role="tabpanel">
            <p className="sys-section-title">
              Outils · {nOn} / {tools.length || "—"}
            </p>
            {tools.slice(0, 24).map((t) => (
              <div key={t.name} className="tool-row">
                <div>
                  <div className="tool-name">{t.name}</div>
                  <div className="tool-desc">
                    {t.description || "Outil S.I.N.D.I.A."}
                  </div>
                </div>
                <button
                  type="button"
                  className="switch"
                  role="switch"
                  aria-checked={t.enabled}
                  aria-label={t.name}
                  disabled={busy === t.name}
                  onClick={() => void toggleTool(t)}
                />
              </div>
            ))}
            <div className="tool-row">
              <div>
                <div className="tool-name">Voix</div>
                <div className="tool-desc">Synthèse Piper & alertes</div>
              </div>
              <button
                type="button"
                className="switch"
                role="switch"
                aria-checked={voice}
                aria-label="Voix"
                onClick={() => {
                  const on = !voice;
                  setVoice(on);
                  setVoiceOn(on);
                }}
              />
            </div>
            {error ? (
              <p style={{ color: "var(--danger)", fontSize: 12 }}>{error}</p>
            ) : null}
          </div>
        ) : null}

        {tab === "mcp" ? (
          <div role="tabpanel">
            <p className="sys-section-title">
              Serveurs MCP · {servers.length}
            </p>
            {servers.length === 0 ? (
              <p style={{ color: "var(--text-dim)", fontSize: 13, padding: 8 }}>
                Aucun serveur MCP configuré.
              </p>
            ) : (
              servers.map((s) => (
                <div key={s.name} className="mcp-row">
                  <div>
                    <div className="mcp-name">{s.name}</div>
                    <div className="mcp-desc">
                      {s.url || s.commande.join(" ") || "local"}
                    </div>
                  </div>
                  <span
                    className="status-dot"
                    title="Configuré"
                    aria-label="Configuré"
                  />
                </div>
              ))
            )}
          </div>
        ) : null}

        {tab === "systeme" ? (
          <div role="tabpanel">
            <p className="sys-section-title">Système</p>
            <div className="sys-row">
              <div className="od-field od-fill">
                <span>Backend</span>
                <span style={{ fontSize: 12, color: "var(--text-dim)" }}>
                  {backendLabel}
                </span>
              </div>
              <span
                className={`status-dot${backendOk ? "" : " off"}`}
                title={backendOk ? "OK" : "Hors ligne"}
                aria-label={backendOk ? "OK" : "Hors ligne"}
              />
            </div>
            <div className="sys-row">
              <div className="od-field od-fill">
                <span>Environnement</span>
                <span style={{ fontSize: 12, color: "var(--text-dim)" }}>
                  local · Piper + Slack
                </span>
              </div>
              <span className="status-dot" title="OK" aria-label="OK" />
            </div>
            {sys ? (
              <div className="sys-row">
                <div className="od-field od-fill">
                  <span>Ressources</span>
                  <span style={{ fontSize: 12, color: "var(--text-dim)" }}>
                    CPU {Math.round(sys.cpu_pct)}% · RAM{" "}
                    {Math.round(sys.ram_pct)}%
                  </span>
                </div>
              </div>
            ) : null}
            <div className="sys-row">
              <div className="od-field od-fill">
                <span>Thème</span>
                <span style={{ fontSize: 12, color: "var(--text-dim)" }}>
                  Anthracite · néon magenta
                </span>
              </div>
            </div>
            {onLogout ? (
              <div className="sys-row">
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    onLogout();
                  }}
                  style={{
                    font: "inherit",
                    fontSize: 12,
                    padding: "6px 10px",
                    borderRadius: 6,
                    border: "1px solid var(--line)",
                    background: "transparent",
                    color: "var(--text)",
                    cursor: "pointer",
                  }}
                >
                  Déconnexion
                </button>
              </div>
            ) : null}
          </div>
        ) : null}

        {tab === "exploration" ? (
          <div role="tabpanel" className="sys-embed">
            <p className="sys-section-title">Exploration</p>
            <ExplorationPanel />
          </div>
        ) : null}

        {tab === "consolidation" ? (
          <div role="tabpanel" className="sys-embed">
            <p className="sys-section-title">Consolidation</p>
            <ConsolidationPanel />
          </div>
        ) : null}

        {tab === "monde" ? (
          <div role="tabpanel" className="sys-embed">
            <p className="sys-section-title">État du monde</p>
            <WorldStatePanel />
            <p className="sys-section-title" style={{ marginTop: 14 }}>
              Plans
            </p>
            <WorldPlansPanel />
          </div>
        ) : null}

        {tab === "causal" ? (
          <div role="tabpanel" className="sys-embed">
            <p className="sys-section-title">Journal causal</p>
            <CausalJournal />
          </div>
        ) : null}

        {tab === "ide" ? (
          <div role="tabpanel" className="sys-embed">
            <IdePanel />
          </div>
        ) : null}

        {tab === "self" ? (
          <div role="tabpanel" className="sys-embed">
            <SelfImprovePanel />
          </div>
        ) : null}
      </div>
    </div>
  );
}
