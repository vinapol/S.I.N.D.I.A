import { useEffect, useRef, useState } from "react";
import {
  activateProject,
  addExplorationLinks,
  getChallengesStatus,
  getExplorationStatus,
  listProjects,
  listSnippets,
  resetChallenges,
  resetExploration,
  setExplorationSujets,
  startChallenges,
  startExploration,
  stepChallenge,
  stepExploration,
  stepExplorationWeb,
  stopChallenges,
  stopExploration,
  type ChallengesStatus,
  type CodeProject,
  type CodeSnippet,
  type ExplorationStatus,
} from "../../api/exploration";
import "./ExplorationPanel.css";

export function ExplorationPanel() {
  const [status, setStatus] = useState<ExplorationStatus | null>(null);
  const [challenges, setChallenges] = useState<ChallengesStatus | null>(null);
  const [snippets, setSnippets] = useState<CodeSnippet[]>([]);
  const [snipLang, setSnipLang] = useState<string>("");
  const [projects, setProjects] = useState<CodeProject[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sujetDraft, setSujetDraft] = useState("");
  const [linkDraft, setLinkDraft] = useState("");
  const live = useRef(true);

  async function refresh() {
    try {
      const [st, ch, sn, pr] = await Promise.all([
        getExplorationStatus(),
        getChallengesStatus(),
        listSnippets({
          langage: snipLang || undefined,
          limit: 12,
        }),
        listProjects(),
      ]);
      if (live.current) {
        setStatus(st);
        setChallenges(ch);
        setSnippets(sn.snippets || []);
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

  async function handleToggle() {
    if (!status) return;
    setBusy(true);
    try {
      if (status.active) {
        setStatus(await stopExploration());
      } else {
        setStatus(
          await startExploration(undefined, undefined, status.sujets || []),
        );
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleAddSujet() {
    const raw = sujetDraft.trim();
    if (!raw || !status) return;
    const next = Array.from(
      new Set([...(status.sujets || []), raw.toLowerCase()]),
    );
    setBusy(true);
    try {
      setStatus(await setExplorationSujets(next));
      setSujetDraft("");
      setChallenges(await getChallengesStatus());
    } finally {
      setBusy(false);
    }
  }

  async function handleRemoveSujet(s: string) {
    if (!status) return;
    const next = (status.sujets || []).filter((x) => x !== s);
    setBusy(true);
    try {
      setStatus(await setExplorationSujets(next));
      setChallenges(await getChallengesStatus());
    } finally {
      setBusy(false);
    }
  }

  async function handleStep() {
    setBusy(true);
    try {
      await stepExploration();
      await refresh();
    } finally {
      setBusy(false);
    }
  }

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

  async function handleReset() {
    setBusy(true);
    try {
      setStatus(await resetExploration());
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleLevel2() {
    if (!challenges) return;
    setBusy(true);
    try {
      if (challenges.active) {
        setChallenges(await stopChallenges());
      } else {
        const next = await startChallenges();
        setChallenges(next);
        if (next.skipped || next.reason) {
          setError(next.reason || "Niveau 2 indisponible");
        }
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleStepChallenge() {
    setBusy(true);
    try {
      await stepChallenge();
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function handleResetChallenges() {
    setBusy(true);
    try {
      setChallenges(await resetChallenges());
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
          <div>Chargement de l'exploration...</div>
        )}
      </div>
    );
  }

  return (
    <div className="expl-panel">
      {error ? <p className="expl-error">{error}</p> : null}

      <div className="expl-header">
        <span>Errance de code (Niveau 1)</span>
        <span className={`expl-status-pill ${status.active ? "active" : "idle"}`}>
          {status.active ? "En cours" : "En pause"}
        </span>
      </div>

      <div className="expl-sujets">
        <label className="expl-sujets-label" htmlFor="expl-sujet-input">
          Sujets désignés
        </label>
        <p className="expl-hint">
          Filtre N1 (fichiers) et N2 (challenges). Vide = tout le périmètre.
        </p>
        <div className="expl-sujets-row">
          <input
            id="expl-sujet-input"
            className="expl-sujet-input"
            value={sujetDraft}
            placeholder="ex. structures, perception, texte…"
            disabled={busy}
            onChange={(e) => setSujetDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                void handleAddSujet();
              }
            }}
          />
          <button
            type="button"
            className="expl-btn"
            disabled={busy || !sujetDraft.trim()}
            onClick={() => void handleAddSujet()}
          >
            Ajouter
          </button>
        </div>
        {(status.sujets || []).length > 0 ? (
          <ul className="expl-sujet-chips">
            {status.sujets.map((s) => (
              <li key={s}>
                <button
                  type="button"
                  className="expl-sujet-chip"
                  disabled={busy}
                  onClick={() => void handleRemoveSujet(s)}
                  title="Retirer"
                >
                  {s} ×
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p className="expl-meta">Aucun filtre — errance large.</p>
        )}
      </div>

      <div className="expl-stats">
        <div className="expl-stat-card">
          <span className="expl-stat-label">Explorés</span>
          <span className="expl-stat-val">
            {status.total_explored} / {status.total_discovered}
          </span>
        </div>
        <div className="expl-stat-card">
          <span className="expl-stat-label">Faits créés</span>
          <span className="expl-stat-val">{status.facts_total}</span>
        </div>
        <div className="expl-stat-card">
          <span className="expl-stat-label">Candidates</span>
          <span className="expl-stat-val">{status.candidates_total}</span>
        </div>
      </div>

      <div className="expl-actions">
        <button
          type="button"
          className={`expl-btn ${status.active ? "" : "primary"}`}
          disabled={busy}
          onClick={() => void handleToggle()}
        >
          {status.active ? "Mettre en pause" : "Démarrer l'errance"}
        </button>
        <button
          type="button"
          className="expl-btn"
          disabled={busy || status.total_remaining === 0}
          onClick={() => void handleStep()}
        >
          Explorer 1 fichier maintenant
        </button>
        <button
          type="button"
          className="expl-btn"
          disabled={busy}
          onClick={() => void handleReset()}
        >
          Réinitialiser
        </button>
      </div>

      {status.recent_history.length > 0 ? (
        <>
          <h4 className="expl-history-title">Dernières découvertes</h4>
          <ul className="expl-history-list">
            {status.recent_history.slice(-5).reverse().map((h, i) => (
              <li key={`${h.file}-${i}`} className="expl-history-item">
                <span className="expl-history-file" title={h.file}>
                  {h.file}
                </span>
                <span className="expl-history-meta">
                  <span>+{h.facts} faits</span>
                  <span>+{h.candidates} cands</span>
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}

      <div className="expl-divider" />

      <div className="expl-header">
        <span>Errance web</span>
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
        <span>Errance active (Niveau 2)</span>
        <span
          className={`expl-status-pill ${
            challenges?.active
              ? "active"
              : challenges?.level2_enabled
                ? "idle"
                : "off"
          }`}
        >
          {!challenges
            ? "…"
            : challenges.active
              ? "En cours"
              : challenges.level2_enabled
                ? "En pause"
                : "Kill switch off"}
        </span>
      </div>

      {challenges ? (
        <>
          <div className="expl-stats">
            <div className="expl-stat-card">
              <span className="expl-stat-label">Challenges</span>
              <span className="expl-stat-val">
                {challenges.challenges.done} / {challenges.challenges.total}
              </span>
            </div>
            <div className="expl-stat-card">
              <span className="expl-stat-label">Passed</span>
              <span className="expl-stat-val">{challenges.snippets.passed}</span>
            </div>
            <div className="expl-stat-card">
              <span className="expl-stat-label">Failed / skip</span>
              <span className="expl-stat-val">
                {challenges.snippets.failed + challenges.snippets.skipped}
              </span>
            </div>
          </div>

          {!challenges.level2_enabled ? (
            <p className="expl-hint">
              Active <code>LEVEL2_ENABLED=1</code> dans{" "}
              <code>backend/.env</code> puis redémarre l’API pour débloquer
              la génération / exécution de code.
            </p>
          ) : null}

          <div className="expl-actions">
            <button
              type="button"
              className={`expl-btn ${challenges.active ? "" : "primary"}`}
              disabled={busy || !challenges.level2_enabled}
              onClick={() => void handleToggleLevel2()}
            >
              {challenges.active
                ? "Pause challenges"
                : "Démarrer les challenges"}
            </button>
            <button
              type="button"
              className="expl-btn"
              disabled={
                busy ||
                !challenges.level2_enabled ||
                challenges.challenges.pending === 0
              }
              onClick={() => void handleStepChallenge()}
            >
              Résoudre 1 challenge
            </button>
            <button
              type="button"
              className="expl-btn"
              disabled={busy}
              onClick={() => void handleResetChallenges()}
            >
              Reset file
            </button>
          </div>

          {challenges.daily ? (
            <p className="expl-hint">
              Aujourd&apos;hui : {challenges.daily.count} /{" "}
              {challenges.daily.max}
              {challenges.challenges.max_difficulte
                ? ` · palier ≤ ${challenges.challenges.max_difficulte}`
                : ""}
            </p>
          ) : null}

          {challenges.recent_history.length > 0 ? (
            <>
              <h4 className="expl-history-title">Derniers challenges</h4>
              <ul className="expl-history-list">
                {challenges.recent_history
                  .slice(-5)
                  .reverse()
                  .map((h, i) => (
                    <li
                      key={`${h.challenge_id}-${i}`}
                      className="expl-history-item"
                    >
                      <span className="expl-history-file" title={h.sujet}>
                        {h.langage ? `${h.langage}/` : ""}
                        {h.sujet}
                      </span>
                      <span className="expl-history-meta">
                        <span>{h.verdict}</span>
                        <span>×{h.tentatives}</span>
                      </span>
                    </li>
                  ))}
              </ul>
            </>
          ) : null}
        </>
      ) : null}

      <div className="expl-divider" />
      <div className="expl-header">
        <span>Snippets validés</span>
        <select
          className="expl-sujet-input"
          value={snipLang}
          disabled={busy}
          onChange={(e) => {
            setSnipLang(e.target.value);
          }}
          onBlur={() => void refresh()}
        >
          <option value="">Tous langages</option>
          <option value="python">python</option>
          <option value="typescript">typescript</option>
        </select>
      </div>
      {snippets.length === 0 ? (
        <p className="expl-hint">Aucun snippet passed pour l’instant.</p>
      ) : (
        <ul className="expl-history-list">
          {snippets.map((s) => (
            <li key={s.id} className="expl-history-item">
              <span
                className="expl-history-file"
                title={s.description}
              >{`[${s.langage}] ${s.sujet}`}</span>
              <span className="expl-history-meta">
                <span>{(s.description || "").slice(0, 48)}</span>
              </span>
            </li>
          ))}
        </ul>
      )}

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
