import { useCallback, useEffect, useState } from "react";
import {
  acceptSelfProposal,
  getSelfStatus,
  listSelfAudit,
  listSelfProposals,
  listSelfWeaknesses,
  rejectSelfProposal,
  runSelfCycle,
  setSelfWeaknessStatut,
  type Faiblesse,
  type SelfAuditEntry,
  type SelfProposal,
  type SelfStatus,
} from "../../api/selfImprove";
import {
  decideLexiconCandidate,
  listLexiconCandidates,
  listLexicons,
  rollbackLexicon,
  type LexiconCandidate,
  type LexiconSummary,
} from "../../api/lexicons";
import { DEFAULT_USER_ID } from "../../lib/identity";
import "./SelfImprovePanel.css";

type TabId = "telemetry" | "weaknesses" | "proposals" | "lexicons";

type Props = {
  refreshKey?: number;
};

function webUntrusted(payload: Record<string, unknown>): boolean {
  if (payload.web_never_high_trust) return true;
  const nested = payload.proposal;
  if (nested && typeof nested === "object" && nested !== null) {
    return Boolean((nested as Record<string, unknown>).web_never_high_trust);
  }
  return Boolean(payload.sources_wrapped);
}

function triggerLabel(c: LexiconCandidate): string {
  const t = c.trigger || {};
  const kind = String(t.kind || "—");
  const hitl = t.hitl_kind ? String(t.hitl_kind) : "";
  return hitl ? `${kind} / ${hitl}` : kind;
}

export function SelfImprovePanel({ refreshKey = 0 }: Props) {
  const [tab, setTab] = useState<TabId>("telemetry");
  const [status, setStatus] = useState<SelfStatus | null>(null);
  const [weaknesses, setWeaknesses] = useState<Faiblesse[]>([]);
  const [proposals, setProposals] = useState<SelfProposal[]>([]);
  const [audit, setAudit] = useState<SelfAuditEntry[]>([]);
  const [lexicons, setLexicons] = useState<LexiconSummary[]>([]);
  const [candidates, setCandidates] = useState<LexiconCandidate[]>([]);
  const [selectedLex, setSelectedLex] = useState<string>("plan_infeasible");
  const [rollbackVer, setRollbackVer] = useState("0");
  const [witnessMsg, setWitnessMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refreshLexicons = useCallback(async () => {
    try {
      const [lx, cands] = await Promise.all([
        listLexicons(),
        listLexiconCandidates({ statut: "pending" }),
      ]);
      setLexicons(lx.items || []);
      setCandidates(cands.items || []);
      if ((lx.items || []).length && !lx.items.some((i) => i.name === selectedLex)) {
        setSelectedLex(lx.items[0].name);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "lexiques indisponibles");
    }
  }, [selectedLex]);

  const refresh = useCallback(async () => {
    try {
      const st = await getSelfStatus(DEFAULT_USER_ID);
      setStatus(st);
      if (!st.enabled) {
        setWeaknesses([]);
        setProposals([]);
        setAudit([]);
      } else {
        const [w, p, a] = await Promise.all([
          listSelfWeaknesses(DEFAULT_USER_ID, { limit: 40 }),
          listSelfProposals(DEFAULT_USER_ID, { limit: 40 }),
          listSelfAudit(DEFAULT_USER_ID, { limit: 30 }),
        ]);
        setWeaknesses(w.items || []);
        setProposals(p.items || []);
        setAudit(a.items || []);
      }
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "self-improve indisponible");
    }
    await refreshLexicons();
  }, [refreshLexicons]);

  useEffect(() => {
    void refresh();
    const t = setInterval(() => void refresh(), 12000);
    return () => clearInterval(t);
  }, [refresh, refreshKey]);

  async function onRunCycle() {
    setBusy(true);
    try {
      const out = await runSelfCycle(DEFAULT_USER_ID);
      if (!out.ok && out.error) setError(out.error);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "cycle impossible");
    } finally {
      setBusy(false);
    }
  }

  async function onDecide(p: SelfProposal, accept: boolean) {
    setBusy(true);
    try {
      const out = accept
        ? await acceptSelfProposal(p.id, p.content_hash)
        : await rejectSelfProposal(p.id, p.content_hash);
      if (!out.ok) setError(out.error || "décision refusée");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "décision impossible");
    } finally {
      setBusy(false);
    }
  }

  async function onWeakStatut(id: string, statut: "etudiee" | "rejetee") {
    setBusy(true);
    try {
      const out = await setSelfWeaknessStatut(id, statut);
      if (!out.ok) setError(out.error || "statut refusé");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "statut impossible");
    } finally {
      setBusy(false);
    }
  }

  async function onLexDecide(c: LexiconCandidate, accept: boolean) {
    setBusy(true);
    setWitnessMsg("");
    try {
      const out = await decideLexiconCandidate(c.id, accept);
      if (!out.ok) {
        setError(out.error || out.reply || "décision refusée");
        if (out.witness_report) {
          const fails = (out.witness_report.failures as string[] | undefined) || [];
          setWitnessMsg(fails.join(" · ") || out.reply || "");
        } else if (out.reply) {
          setWitnessMsg(out.reply);
        }
      } else {
        setWitnessMsg(out.reply || (accept ? "Activée." : "Rejetée."));
      }
      await refreshLexicons();
    } catch (e) {
      setError(e instanceof Error ? e.message : "décision impossible");
    } finally {
      setBusy(false);
    }
  }

  async function onRollback() {
    setBusy(true);
    try {
      const ver = Number.parseInt(rollbackVer, 10);
      if (Number.isNaN(ver) || ver < 0) {
        setError("version invalide");
        return;
      }
      const out = await rollbackLexicon(selectedLex, ver);
      if (!out.ok) setError(out.error || "rollback refusé");
      else setWitnessMsg(out.reply || `Retour version ${ver}`);
      await refreshLexicons();
    } catch (e) {
      setError(e instanceof Error ? e.message : "rollback impossible");
    } finally {
      setBusy(false);
    }
  }

  const enabled = Boolean(status?.enabled);
  const usage = status?.usage || {};
  const limits = status?.limits || {};
  const currentLex = lexicons.find((l) => l.name === selectedLex) || null;
  const pendingForLex = candidates.filter(
    (c) => !selectedLex || c.lexicon === selectedLex,
  );

  return (
    <div className="si-panel">
      <div className="si-head">
        <h3 className="si-title">Auto-amélioration</h3>
        <span className={`si-badge ${enabled ? "on" : "off"}`}>
          {enabled ? "ON" : "OFF"}
        </span>
      </div>

      {!enabled ? (
        <p className="si-hint">
          Désactivé — pose{" "}
          <code>SELF_IMPROVE_ENABLED=1</code> (et{" "}
          <code>SELF_IMPROVE_SCHEDULER=1</code> pour le cycle de fond). L&apos;onglet
          Lexiques reste disponible.
        </p>
      ) : null}

      <div className="si-tabs" role="tablist" aria-label="Self-improve">
        {(
          [
            ["telemetry", "Télémétrie"],
            ["weaknesses", "Faiblesses"],
            ["proposals", "Propositions"],
            ["lexicons", "Lexiques"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={`si-tab${tab === id ? " on" : ""}`}
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>

      {error ? <p className="si-error">{error}</p> : null}

      {tab === "telemetry" ? (
        <div role="tabpanel">
          <div className="si-stats">
            <div className="si-stat">
              <span className="si-stat-label">Traces</span>
              <span className="si-stat-val">{status?.n_traces ?? "—"}</span>
            </div>
            <div className="si-stat">
              <span className="si-stat-label">Cycles</span>
              <span className="si-stat-val">
                {usage.cycles ?? 0}/{limits.cycles ?? "—"}
              </span>
            </div>
            <div className="si-stat">
              <span className="si-stat-label">Web</span>
              <span className="si-stat-val">
                {usage.web_queries ?? 0}/{limits.web_queries ?? "—"}
              </span>
            </div>
            <div className="si-stat">
              <span className="si-stat-label">Scheduler</span>
              <span className="si-stat-val">
                {status?.scheduler_running ? "actif" : "off"}
              </span>
            </div>
          </div>
          <div className="si-actions" style={{ marginTop: 10 }}>
            <button
              type="button"
              className="si-btn"
              disabled={!enabled || busy}
              onClick={() => void onRunCycle()}
            >
              Lancer un cycle
            </button>
            <button
              type="button"
              className="si-btn"
              disabled={busy}
              onClick={() => void refresh()}
            >
              Rafraîchir
            </button>
          </div>
          {audit.length === 0 ? (
            <p className="si-empty" style={{ marginTop: 10 }}>
              Aucune entrée d&apos;audit aujourd&apos;hui.
            </p>
          ) : (
            <ul className="si-list" style={{ marginTop: 10 }}>
              {audit.slice(-8).reverse().map((e, i) => (
                <li key={`${e.ts}-${i}`} className="si-item">
                  <div className="si-item-head">
                    <span className="si-module">{e.phase || "?"}</span>
                    <span className="si-meta">{e.ts || ""}</span>
                  </div>
                  <p className="si-body si-meta">
                    {String((e.payload || {}).kind || "—")}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}

      {tab === "weaknesses" ? (
        <div role="tabpanel">
          {!enabled ? (
            <p className="si-empty">Flag OFF — registre inaccessible.</p>
          ) : weaknesses.length === 0 ? (
            <p className="si-empty">Aucune faiblesse enregistrée.</p>
          ) : (
            <ul className="si-list">
              {weaknesses.map((w) => (
                <li key={w.id} className="si-item">
                  <div className="si-item-head">
                    <span className="si-module">{w.module}</span>
                    <span className="si-meta">{w.statut}</span>
                    <span className="si-meta">
                      impact {w.impact} · conf {w.confidence}
                    </span>
                  </div>
                  <p className="si-body">{w.symptom}</p>
                  {w.hypothesis ? (
                    <p className="si-meta">{w.hypothesis}</p>
                  ) : null}
                  {w.statut === "ouverte" ? (
                    <div className="si-actions" style={{ marginTop: 8 }}>
                      <button
                        type="button"
                        className="si-btn"
                        disabled={busy}
                        onClick={() => void onWeakStatut(w.id, "etudiee")}
                      >
                        Étudiée
                      </button>
                      <button
                        type="button"
                        className="si-btn danger"
                        disabled={busy}
                        onClick={() => void onWeakStatut(w.id, "rejetee")}
                      >
                        Rejetée
                      </button>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}

      {tab === "proposals" ? (
        <div role="tabpanel">
          <p className="si-hint">
            Accepter marque la proposition — aucun export de patch automatique.
            Les sources web restent non fiables.
          </p>
          {!enabled ? (
            <p className="si-empty">Flag OFF.</p>
          ) : proposals.length === 0 ? (
            <p className="si-empty">Aucune proposition.</p>
          ) : (
            <ul className="si-list">
              {proposals.map((p) => (
                <li key={p.id} className="si-item">
                  <div className="si-item-head">
                    <span className="si-module">{p.summary || "Proposition"}</span>
                    <span className="si-meta">{p.statut}</span>
                  </div>
                  {webUntrusted(p.payload || {}) ? (
                    <p className="si-warn">
                      Sources web marquées non fiables
                    </p>
                  ) : null}
                  <p className="si-hash">hash {p.content_hash.slice(0, 16)}…</p>
                  {p.statut === "pending" ? (
                    <div className="si-actions" style={{ marginTop: 8 }}>
                      <button
                        type="button"
                        className="si-btn ok"
                        disabled={busy}
                        onClick={() => void onDecide(p, true)}
                      >
                        Accepter
                      </button>
                      <button
                        type="button"
                        className="si-btn danger"
                        disabled={busy}
                        onClick={() => void onDecide(p, false)}
                      >
                        Refuser
                      </button>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}

      {tab === "lexicons" ? (
        <div role="tabpanel">
          <p className="si-hint">
            Vue effective (base + surcouche), candidates HITL/LLM/chat, validation
            avec phrases témoins, retour à une version.
          </p>
          <div className="si-actions" style={{ marginBottom: 8 }}>
            <label className="si-meta" htmlFor="si-lex-select">
              Lexique
            </label>
            <select
              id="si-lex-select"
              className="si-select"
              value={selectedLex}
              onChange={(e) => setSelectedLex(e.target.value)}
            >
              {lexicons.map((l) => (
                <option key={l.name} value={l.name}>
                  {l.name} (v{l.user_version})
                </option>
              ))}
            </select>
            <button
              type="button"
              className="si-btn"
              disabled={busy}
              onClick={() => void refreshLexicons()}
            >
              Rafraîchir
            </button>
          </div>

          {currentLex ? (
            <div className="si-lex-view">
              <p className="si-meta">
                base v{currentLex.base_version} · utilisateur v
                {currentLex.user_version}
              </p>
              <ul className="si-list si-lex-groups">
                {Object.entries(currentLex.groups || {}).map(([grp, vals]) => (
                  <li key={grp} className="si-item">
                    <div className="si-item-head">
                      <span className="si-module">{grp}</span>
                      <span className="si-meta">{vals.length} entrées</span>
                    </div>
                    <p className="si-body si-meta">
                      {(vals || []).slice(0, 12).join(", ")}
                      {vals.length > 12 ? "…" : ""}
                    </p>
                  </li>
                ))}
              </ul>
              <div className="si-actions" style={{ marginTop: 8 }}>
                <label className="si-meta" htmlFor="si-lex-rollback">
                  Revenir à la version
                </label>
                <input
                  id="si-lex-rollback"
                  className="si-input"
                  type="number"
                  min={0}
                  value={rollbackVer}
                  onChange={(e) => setRollbackVer(e.target.value)}
                />
                <button
                  type="button"
                  className="si-btn"
                  disabled={busy}
                  onClick={() => void onRollback()}
                >
                  Rollback
                </button>
              </div>
            </div>
          ) : (
            <p className="si-empty">Aucun lexique chargé.</p>
          )}

          {witnessMsg ? <p className="si-result">{witnessMsg}</p> : null}

          <h4 className="si-subtitle">Candidates en attente</h4>
          {pendingForLex.length === 0 ? (
            <p className="si-empty">Aucune candidate pending.</p>
          ) : (
            <ul className="si-list">
              {pendingForLex.map((c) => (
                <li key={c.id} className="si-item">
                  <div className="si-item-head">
                    <span className="si-module">
                      n° {c.short_id} · {c.op} « {c.value} »
                    </span>
                    <span className="si-meta">
                      {c.lexicon}/{c.grp}
                    </span>
                  </div>
                  <p className="si-meta">
                    source {c.source} · déclencheur {triggerLabel(c)}
                  </p>
                  {Array.isArray(c.evidence) && c.evidence.length > 0 ? (
                    <p className="si-meta">
                      preuves : {c.evidence.length}
                    </p>
                  ) : (
                    <p className="si-meta">preuves : aucune</p>
                  )}
                  {c.witness_report &&
                  Array.isArray(
                    (c.witness_report as { failures?: string[] }).failures,
                  ) &&
                  ((c.witness_report as { failures?: string[] }).failures || [])
                    .length > 0 ? (
                    <p className="si-warn">
                      Témoins :{" "}
                      {(
                        (c.witness_report as { failures?: string[] }).failures ||
                        []
                      ).join(" · ")}
                    </p>
                  ) : null}
                  <div className="si-actions" style={{ marginTop: 8 }}>
                    <button
                      type="button"
                      className="si-btn ok"
                      disabled={busy}
                      onClick={() => void onLexDecide(c, true)}
                    >
                      Valider
                    </button>
                    <button
                      type="button"
                      className="si-btn danger"
                      disabled={busy}
                      onClick={() => void onLexDecide(c, false)}
                    >
                      Refuser
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : null}
    </div>
  );
}
