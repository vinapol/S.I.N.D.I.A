import { useEffect, useRef, useState } from "react";
import {
  getChallengesStatus,
  getExplorationStatus,
  resetChallenges,
  resetExploration,
  startChallenges,
  startExploration,
  stepChallenge,
  stepExploration,
  stopChallenges,
  stopExploration,
  type ChallengesStatus,
  type ExplorationStatus,
} from "../../api/exploration";
import "./ExplorationPanel.css";

export function ExplorationPanel() {
  const [status, setStatus] = useState<ExplorationStatus | null>(null);
  const [challenges, setChallenges] = useState<ChallengesStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const live = useRef(true);

  async function refresh() {
    try {
      const [st, ch] = await Promise.all([
        getExplorationStatus(),
        getChallengesStatus(),
      ]);
      if (live.current) {
        setStatus(st);
        setChallenges(ch);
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
        setStatus(await startExploration());
      }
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
    </div>
  );
}
