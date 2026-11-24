import { useEffect, useRef, useState } from "react";
import {
  acceptConsolidationProposal,
  getConsolidationStatus,
  listConsolidationProposals,
  rejectConsolidationProposal,
  startConsolidation,
  stepConsolidation,
  stopConsolidation,
  type ConsolidationProposal,
  type ConsolidationStatus,
} from "../../api/consolidation";
import "./ConsolidationPanel.css";

function labelProposal(p: ConsolidationProposal): string {
  const pl = p.payload || {};
  if (p.kind === "dedup_retract") {
    const n = Array.isArray(pl.retract_ids) ? pl.retract_ids.length : 0;
    const content = String(pl.content || "").slice(0, 72);
    return `Dédup ×${n + 1} — ${content}${content.length >= 72 ? "…" : ""}`;
  }
  if (p.kind === "symbol_merge") {
    return `Fusion symbole « ${pl.ancien} » → « ${pl.nouveau} »`;
  }
  return p.fingerprint;
}

export function ConsolidationPanel() {
  const [status, setStatus] = useState<ConsolidationStatus | null>(null);
  const [proposals, setProposals] = useState<ConsolidationProposal[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const live = useRef(true);

  async function refresh() {
    try {
      const [st, prop] = await Promise.all([
        getConsolidationStatus(),
        listConsolidationProposals(),
      ]);
      if (live.current) {
        setStatus(st);
        setProposals(prop.proposals || []);
        setError("");
      }
    } catch (e) {
      if (live.current) {
        setError(e instanceof Error ? e.message : "consolidation indisponible");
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
      setStatus(
        status.active ? await stopConsolidation() : await startConsolidation(),
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleStep() {
    setBusy(true);
    try {
      await stepConsolidation();
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  async function handleDecide(id: string, accept: boolean) {
    setBusy(true);
    try {
      if (accept) {
        await acceptConsolidationProposal(id);
      } else {
        await rejectConsolidationProposal(id);
      }
      await refresh();
    } finally {
      setBusy(false);
    }
  }

  const totals = status?.totals || {};

  return (
    <div className="consol-panel">
      <div className="consol-header">
        <span>Consolidation (« sommeil »)</span>
        <span
          className={`consol-pill ${status?.active ? "active" : "idle"}`}
        >
          {status?.active ? "actif" : "pause"}
        </span>
      </div>

      <p className="consol-hint">
        Dédup et fusions de symboles en file HITL ; généralisations → À
        valider ; érosion lente des règles non vérifiées.
      </p>

      <div className="consol-stats">
        <div className="consol-stat">
          <span className="consol-stat-label">à valider</span>
          <span className="consol-stat-val">
            {status?.pending_proposals ?? "—"}
          </span>
        </div>
        <div className="consol-stat">
          <span className="consol-stat-label">dédups proposés</span>
          <span className="consol-stat-val">
            {totals.dedup_proposes ?? 0}
          </span>
        </div>
        <div className="consol-stat">
          <span className="consol-stat-label">règles érodées</span>
          <span className="consol-stat-val">
            {totals.rules_eroded ?? 0}
          </span>
        </div>
      </div>

      <div className="consol-actions">
        <button
          type="button"
          className="consol-btn primary"
          disabled={busy || !status}
          onClick={() => void handleToggle()}
        >
          {status?.active ? "Mettre en pause" : "Démarrer"}
        </button>
        <button
          type="button"
          className="consol-btn"
          disabled={busy}
          onClick={() => void handleStep()}
        >
          Un tour
        </button>
      </div>

      {status?.last_run ? (
        <p className="consol-meta">Dernier tour : {status.last_run}</p>
      ) : null}

      {proposals.length > 0 ? (
        <ul className="consol-list">
          {proposals.slice(0, 8).map((p) => (
            <li key={p.id} className="consol-item">
              <span className="consol-item-txt">{labelProposal(p)}</span>
              <span className="consol-item-actions">
                <button
                  type="button"
                  className="consol-btn ok"
                  disabled={busy}
                  onClick={() => void handleDecide(p.id, true)}
                >
                  Accepter
                </button>
                <button
                  type="button"
                  className="consol-btn"
                  disabled={busy}
                  onClick={() => void handleDecide(p.id, false)}
                >
                  Rejeter
                </button>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="consol-meta">Aucune proposition en attente.</p>
      )}

      {error ? <p className="consol-error">{error}</p> : null}
    </div>
  );
}
