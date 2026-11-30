import { useEffect, useRef, useState } from "react";
import {
  activateProject,
  addExplorationLinks,
  getExplorationStatus,
  listProjects,
  stepExplorationWeb,
  type CodeProject,
  type ExplorationStatus,
} from "../../api/exploration";
import "./ExplorationPanel.css";

export function ExplorationPanel() {
  const [status, setStatus] = useState<ExplorationStatus | null>(null);
  const [projects, setProjects] = useState<CodeProject[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [linkDraft, setLinkDraft] = useState("");
  const live = useRef(true);

  async function refresh() {
    try {
      const [st, pr] = await Promise.all([
        getExplorationStatus(),
        listProjects(),
      ]);
      if (live.current) {
        setStatus(st);
        setProjects(pr.projects || []);
        setError("");
      }
    } catch (e) {
      if (live.current) {
        setError(e instanceof Error ? e.message : "exploration indisponible");
      }
    }
  }

  useEffect(() => {
    live.current = true;
    void refresh();
    const timer = setInterval(() => {
      void refresh();
    }, 5000);
    return () => {
      live.current = false;
      clearInterval(timer);
    };
  }, []);

  async function handleAddLinks() {
    const raw = linkDraft.trim();
    if (!raw) return;
    const urls = raw
      .split(/[\s,;]+/)
      .map((u) => u.trim())
      .filter((u) => /^https?:\/\//i.test(u) || /^www\./i.test(u));
    if (urls.length === 0) {
      setError("Colle une ou plusieurs URLs http(s).");
      return;
    }
    setBusy(true);
    try {
      setStatus(await addExplorationLinks(urls));
      setLinkDraft("");
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "ajout de liens échoué");
    } finally {
      setBusy(false);
    }
  }

  async function handleStepWeb() {
    setBusy(true);
    try {
      await stepExplorationWeb();
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  if (!status) {
    return (
      <div className="expl-panel">
        {error ? (
          <p className="expl-error">{error}</p>
        ) : (
          <div>Chargement de l&apos;exploration...</div>
        )}
      </div>
    );
  }

  return (
    <div className="expl-panel">
      {error ? <p className="expl-error">{error}</p> : null}

      <div className="expl-header">
        <span>Exploration web</span>
        <span
          className={`expl-status-pill ${
            (status.web?.pending || 0) > 0 ? "active" : "idle"
          }`}
        >
          {status.web?.pending || 0} en file
        </span>
      </div>

      <div className="expl-sujets">
        <label className="expl-sujets-label" htmlFor="expl-link-input">
          Liens à parcourir
        </label>
        <p className="expl-hint">
          Colle des URLs ; SINDIA lit la page, extrait des faits sourcés
          (web:…) et suit quelques liens same-host.
        </p>
        <div className="expl-sujets-row">
          <input
            id="expl-link-input"
            className="expl-sujet-input"
            value={linkDraft}
            placeholder="https://…"
            disabled={busy}
            onChange={(e) => setLinkDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void handleAddLinks();
              }
            }}
          />
          <button
            type="button"
            className="expl-btn primary"
            disabled={busy || !linkDraft.trim()}
            onClick={() => void handleAddLinks()}
          >
            Ajouter
          </button>
        </div>
      </div>

      <div className="expl-stats">
        <div className="expl-stat-card">
          <span className="expl-stat-label">File web</span>
          <span className="expl-stat-val">
            {status.web?.done || 0} / {status.web?.total || 0}
          </span>
        </div>
        <div className="expl-stat-card">
          <span className="expl-stat-label">Faits web</span>
          <span className="expl-stat-val">{status.web_facts_total || 0}</span>
        </div>
        <div className="expl-stat-card">
          <span className="expl-stat-label">Échecs</span>
          <span className="expl-stat-val">{status.web?.failed || 0}</span>
        </div>
      </div>

      <div className="expl-actions">
        <button
          type="button"
          className="expl-btn"
          disabled={busy || (status.web?.pending || 0) === 0}
          onClick={() => void handleStepWeb()}
        >
          Lire 1 lien maintenant
        </button>
      </div>

      {(status.web_history || []).length > 0 ? (
        <>
          <h4 className="expl-history-title">Dernières pages</h4>
          <ul className="expl-history-list">
            {[...(status.web_history || [])]
              .slice(-5)
              .reverse()
              .map((h, i) => (
                <li key={`${h.url}-${i}`} className="expl-history-item">
                  <span className="expl-history-file" title={h.url}>
                    {h.title || h.url}
                  </span>
                  <span className="expl-history-meta">
                    <span>{h.ok ? `+${h.facts || 0} faits` : "échec"}</span>
                  </span>
                </li>
              ))}
          </ul>
        </>
      ) : null}

      <div className="expl-divider" />
      <div className="expl-header">
        <span>Projets</span>
      </div>
      {projects.length === 0 ? (
        <p className="expl-hint">Aucun projet enregistré.</p>
      ) : (
        <ul className="expl-history-list">
          {projects.map((p) => (
            <li key={p.id} className="expl-history-item">
              <span
                className="expl-history-file"
                title={p.root_path || p.description || undefined}
              >
                {p.active ? "● " : "○ "}
                {p.name}
                {p.kind ? ` · ${p.kind}` : ""} ({p.stack})
              </span>
              <span className="expl-history-meta">
                {!p.active ? (
                  <button
                    type="button"
                    className="expl-btn"
                    disabled={busy}
                    onClick={() => {
                      void (async () => {
                        setBusy(true);
                        try {
                          await activateProject(p.id);
                          await refresh();
                        } finally {
                          setBusy(false);
                        }
                      })();
                    }}
                  >
                    Activer
                  </button>
                ) : (
                  <span>actif</span>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
