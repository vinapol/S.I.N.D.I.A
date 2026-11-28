import { useEffect, useState } from "react";
import {
  decideToolRequest,
  fetchToolRequestSpec,
  listToolRequests,
  type ToolRequest,
} from "../../api/toolRequests";
import "./ToolRequestsPanel.css";
import { DEFAULT_USER_ID } from "../../lib/identity";

export function ToolRequestsPanel() {
  const [pending, setPending] = useState<ToolRequest[]>([]);
  const [fulfilled, setFulfilled] = useState<ToolRequest[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  async function refresh() {
    try {
      const [p, f] = await Promise.all([
        listToolRequests(DEFAULT_USER_ID, "pending"),
        listToolRequests(DEFAULT_USER_ID, "fulfilled"),
      ]);
      if (p.ok && p.data) setPending(p.data);
      if (f.ok && f.data) setFulfilled((f.data || []).slice(0, 5));
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "tool requests indisponibles");
    }
  }

  useEffect(() => {
    void refresh();
    const t = setInterval(() => void refresh(), 10000);
    return () => clearInterval(t);
  }, []);

  async function onDecide(id: string, accept: boolean) {
    setBusy(true);
    try {
      await decideToolRequest(id, accept);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onCopy(id: string) {
    setBusy(true);
    try {
      const res = await fetchToolRequestSpec(id);
      if (!res.ok || !res.markdown) {
        setError(res.error || "spec introuvable");
        return;
      }
      await navigator.clipboard.writeText(res.markdown);
      setCopiedId(id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : "copie impossible");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="tr-panel">
      {error ? <p className="tr-error">{error}</p> : null}
      <p className="tr-hint">
        Sindia formalise un besoin d’outil ; tu l’implémentes dans Cursor puis
        tu marques fulfilled. File à relire :{" "}
        <code>tool_requests/PENDING.md</code>.
      </p>
      {pending.length === 0 ? (
        <p className="tr-empty">
          Aucune demande en attente. Au chat : « j’ai besoin d’un outil pour… ».
        </p>
      ) : (
        <ul className="tr-list">
          {pending.map((r) => (
            <li key={r.id} className="tr-item">
              <div className="tr-head">
                <span className="tr-slug">{r.name_slug}</span>
                <span className="tr-prio">prio {r.priority ?? 5}</span>
                <span className="tr-source">{r.source}</span>
              </div>
              <p className="tr-intent">{r.intent}</p>
              {r.why ? <p className="tr-why">{r.why}</p> : null}
              {r.md_path ? <p className="tr-path">{r.md_path}</p> : null}
              <div className="tr-actions">
                <button
                  type="button"
                  className={`tr-btn${copiedId === r.id ? " copied" : ""}`}
                  disabled={busy}
                  onClick={() => void onCopy(r.id)}
                >
                  {copiedId === r.id ? "Copié" : "Copier spec"}
                </button>
                <button
                  type="button"
                  className="tr-btn ok"
                  disabled={busy}
                  onClick={() => void onDecide(r.id, true)}
                >
                  Approuver
                </button>
                <button
                  type="button"
                  className="tr-btn"
                  disabled={busy}
                  onClick={() => void onDecide(r.id, false)}
                >
                  Rejeter
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {fulfilled.length > 0 ? (
        <>
          <p className="tr-section-title">Récemment livrés</p>
          <ul className="tr-list">
            {fulfilled.map((r) => (
              <li key={r.id} className="tr-item">
                <div className="tr-head">
                  <span className="tr-slug">{r.name_slug}</span>
                  <span className="tr-source">fulfilled</span>
                </div>
                <p className="tr-intent">{r.intent}</p>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  );
}
