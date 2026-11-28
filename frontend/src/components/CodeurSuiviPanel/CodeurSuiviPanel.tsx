import { useCallback, useEffect, useState } from "react";
import {
  closeCodeurSuivi,
  listCodeurSuivi,
  type CodeurSuiviItem,
} from "../../api/codeurSuivi";
import "./CodeurSuiviPanel.css";

function shortDate(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return d.toLocaleDateString("fr-FR", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function statusLabel(status: string): string {
  if (status === "ready") return "prêt";
  if (status === "error") return "erreur";
  if (status === "soft") return "veille";
  return status || "?";
}

function itemErrorText(it: CodeurSuiviItem): string {
  const raw = (it.error || "").trim();
  if (raw) return raw;
  if (it.status === "error") {
    return "Échec de la génération pitch Texer (détail indisponible).";
  }
  if (it.status === "soft") {
    return "Signal IT sans lien Codeur/Texer — rien à ouvrir pour l’instant.";
  }
  return "";
}

export function CodeurSuiviPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const [items, setItems] = useState<CodeurSuiviItem[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const res = await listCodeurSuivi({ limit: 40 });
      setItems(res.data || []);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh, refreshKey]);

  async function onClose(id: string, reason: "done" | "no_reply" = "done") {
    setBusy(true);
    try {
      await closeCodeurSuivi(id, reason);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="codeur-suivi">
      <div className="codeur-suivi-head">
        <p className="codeur-suivi-sub">
          Offres Codeur suivies dans SINDIA (liens Slack). Ouvre Texer / Codeur,
          réponds manuellement — pas de création d&apos;opp ni d&apos;envoi auto.
        </p>
        <button
          type="button"
          className="codeur-scan-btn"
          disabled={busy}
          onClick={() => void refresh()}
        >
          Rafraîchir
        </button>
      </div>
      {error ? <p className="codeur-suivi-err">{error}</p> : null}
      {items.length === 0 ? (
        <p className="codeur-suivi-empty">
          Aucun pitch en attente. Les messages Slack IT/Codeur apparaîtront ici
          avec le lien plateforme.
        </p>
      ) : (
        <ul className="codeur-suivi-list">
          {items.map((it) => {
            const errText = itemErrorText(it);
            return (
              <li key={it.id} className={`status-${it.status || "soft"}`}>
                <div className="codeur-suivi-main">
                  <strong title={it.title}>
                    <span
                      className={`codeur-suivi-badge ${it.status || "soft"}`}
                    >
                      {statusLabel(it.status)}
                    </span>
                    {it.title || "Codeur"}
                  </strong>
                </div>
                <div className="codeur-suivi-actions">
                  {it.texer_url ? (
                    <a
                      className="primary"
                      href={it.texer_url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Ouvrir Texer
                    </a>
                  ) : null}
                  {it.codeur_url ? (
                    <a
                      href={it.codeur_url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      Codeur
                    </a>
                  ) : null}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void onClose(it.id, "done")}
                  >
                    Fait
                  </button>
                  <button
                    type="button"
                    className="muted"
                    disabled={busy}
                    title="Retirer sans répondre"
                    onClick={() => void onClose(it.id, "no_reply")}
                  >
                    Ne pas répondre
                  </button>
                </div>
                {errText ? (
                  <p
                    className={`codeur-suivi-msg ${
                      it.status === "error" ? "is-error" : "is-info"
                    }`}
                    role={it.status === "error" ? "alert" : "status"}
                  >
                    {errText}
                  </p>
                ) : null}
                <div className="codeur-suivi-meta">
                  {shortDate(it.updated_at || it.at)}
                  {it.texer_url ? ` · ${it.texer_url}` : ""}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
