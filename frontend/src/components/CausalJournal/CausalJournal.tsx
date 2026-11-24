import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  createRegle,
  decideCausalCandidate,
  getCausalCandidates,
  getCausalJournal,
  supprimerRegle,
  type CausalCandidate,
  type CausalJournal as CausalJournalData,
  type RegleInput,
} from "../../api/causalite";
import { confiancePct, formatDateFr } from "../../lib/dates";
import "./CausalJournal.css";

/** Libellé humain d'un déclencheur « cpu_pct > 5 ». */
function declencheur(
  metrique: string, op: string, seuil: number | null, periodes: number | null,
): string {
  const s = seuil === null ? "" : String(seuil);
  const p = periodes && periodes > 1 ? ` (x${periodes})` : "";
  return `${metrique} ${op} ${s}${p}`;
}

/** Verdict de prédiction → badge (correcte / fausse / indéterminée / en attente). */
function verdictBadge(verdict: CausalJournalData["predictions"][number]["verdict"]) {
  if (verdict === "correcte") return <span className="cj verdict ok">correcte</span>;
  if (verdict === "fausse") return <span className="cj verdict ko">fausse</span>;
  if (verdict === "indeterminee")
    return <span className="cj verdict indec">indéterminée</span>;
  return <span className="cj verdict attente">en attente</span>;
}

const OPS = [">", "<", ">=", "<=", "=="];

/** Délai observé → libellé humain (90 s, 12 min, 1 h). */
function delaiHumain(secondes: number): string {
  if (secondes < 60) return `${secondes} s`;
  if (secondes < 3600) return `${Math.round(secondes / 60)} min`;
  return `${Math.round(secondes / 3600)} h`;
}

/** Journal causal : règles (création, suppression, confiance par verdicts)
 * et prédictions (verdict) — la Phase 4 visible sans curl. */
export function CausalJournal() {
  const [journal, setJournal] = useState<CausalJournalData | null>(null);
  const [candidates, setCandidates] = useState<CausalCandidate[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // formulaire règle
  const [metrique, setMetrique] = useState("cpu_pct");
  const [op, setOp] = useState(">");
  const [seuil, setSeuil] = useState("5");
  const [kind, setKind] = useState<"evenement" | "tool" | "predire">("evenement");
  const [evenement, setEvenement] = useState("");
  const [toolName, setToolName] = useState("");
  const [prediction, setPrediction] = useState("");
  const [delaiS, setDelaiS] = useState("60");
  const [avecVerif, setAvecVerif] = useState(false);
  const [verifMetrique, setVerifMetrique] = useState("ram_pct");
  const [verifSeuil, setVerifSeuil] = useState("1");

  const refresh = useCallback(async () => {
    try {
      const j = await getCausalJournal();
      setJournal(j);
      try {
        setCandidates(await getCausalCandidates());
      } catch {
        setCandidates([]);
      }
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 10000);
    return () => clearInterval(id);
  }, [refresh]);

  async function onCreer(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const r: RegleInput = {
        metrique: metrique.trim(),
        op,
        seuil: Number(seuil),
        action_kind: kind,
      };
      if (kind === "evenement") r.evenement = evenement.trim() || null;
      if (kind === "tool") r.tool_name = toolName.trim() || null;
      if (kind === "predire") {
        r.prediction = prediction.trim() || null;
        r.delai_s = Math.max(0, Number(delaiS) || 0);
        r.verification =
          avecVerif && verifMetrique.trim()
            ? {
                type: "metrique_inf",
                metrique: verifMetrique.trim(),
                seuil: Number(verifSeuil) || 0,
              }
            : null;
      }
      await createRegle(r);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onSupprimer(regleId: string) {
    setBusy(true);
    try {
      await supprimerRegle(regleId);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  async function onDeciderCandidate(candidateId: string, accept: boolean) {
    setBusy(true);
    try {
      await decideCausalCandidate(candidateId, accept);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  if (error && !journal && !busy) return <p className="cj-error">{error}</p>;
  if (!journal) return <p className="cj-loading">journal…</p>;

  const { regles, predictions } = journal;
  return (
    <div className="cj">
      {error ? <p className="cj-error">{error}</p> : null}

      {journal && journal.causal_learn_active === false ? (
        <p className="cj-hint">
          Apprentissage causal machine coupé (CAUSAL_LEARN_ACTIVE=0) — focus
          organisation / mail / prospection.
        </p>
      ) : null}

      {candidates.length > 0 ? (
        <section className="cj-cands">
          <h4 className="cj-cands-title">
            candidates causales apprises
            <span className="cj-cands-count">{candidates.length}</span>
          </h4>
          <p className="cj-cands-sub">
            Corrélations observées dans les mesures. Accepter crée une règle à
            confiance basse (0,30) — les verdicts l'affineront. Rejeter retire
            la corrélation pour de bon.
          </p>
          <ul className="cj-list">
            {candidates.map((c) => (
              <li key={c.id} className="cj-rule cj-cand">
                <span className="cj-rule-cond">
                  si {c.metrique_a} {c.op} {c.seuil_a} → {c.metrique_b} {c.op}{" "}
                  {c.seuil_b} dans ~{delaiHumain(c.delai_moyen_s)}
                </span>
                <span className="cj-rule-meta">
                  appris : {c.occurrences}/{c.occasions} (
                  {Math.round(c.taux * 100)} %) · fenêtre{" "}
                  {delaiHumain(c.fenetre_s)}
                </span>
                <span className="cj-cand-actions">
                  <button
                    type="button"
                    className="cj-btn ok"
                    disabled={busy}
                    onClick={() => void onDeciderCandidate(c.id, true)}
                  >
                    Accepter
                  </button>
                  <button
                    type="button"
                    className="cj-btn-del"
                    disabled={busy}
                    onClick={() => void onDeciderCandidate(c.id, false)}
                  >
                    Rejeter
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <p className="cj-count">
        {regles.length} règle{regles.length > 1 ? "s" : ""} ·{" "}
        {predictions.length} prédiction{predictions.length > 1 ? "s" : ""}
        {journal?.prediction_min_confiance != null
          ? ` · seuil prédire ≥ ${Math.round(journal.prediction_min_confiance * 100)} %`
          : ""}
      </p>

      {journal?.stats_regles && journal.stats_regles.length > 0 ? (
        <section className="cj-stats">
          <p className="cj-count">taux de réussite par règle</p>
          <ul className="cj-list">
            {[...journal.stats_regles]
              .sort((a, b) => {
                const ta = a.taux_reussite ?? -1;
                const tb = b.taux_reussite ?? -1;
                return tb - ta;
              })
              .slice(0, 6)
              .map((s) => (
                <li key={s.rule_id} className="cj-pred">
                  <span className="cj-pred-txt">
                    {s.metrique}
                    {s.taux_reussite == null
                      ? " — pas encore jugée"
                      : ` — ${Math.round(s.taux_reussite * 100)} % (${s.correctes}/${s.jugees})`}
                  </span>
                  <span className="cj-pred-meta">
                    confiance {confiancePct(s.confiance)}
                    {s.active ? "" : " · inactive"}
                    {s.en_attente ? ` · ${s.en_attente} en attente` : ""}
                  </span>
                </li>
              ))}
          </ul>
        </section>
      ) : null}

      {regles.length > 0 ? (
        <ul className="cj-list">
          {regles.map((r) => (
            <li key={r.id} className={`cj-rule${r.active ? "" : " off"}`}>
              <span className="cj-rule-cond">
                si {declencheur(r.metrique, r.op, r.seuil, r.periodes)}
              </span>
              <span className="cj-rule-act">
                {r.action_kind === "predire"
                  ? `prédire « ${r.prediction ?? ""} »`
                  : r.action_kind === "tool"
                    ? `lancer ${r.tool_name ?? "outil"}`
                    : `événement « ${r.evenement ?? ""} »`}
              </span>
              <span className="cj-rule-meta">
                confiance {confiancePct(r.confiance)}
                {r.active ? "" : " · inactive"}
                {r.dernier_declenchement
                  ? ` · dernier ${formatDateFr(r.dernier_declenchement)}`
                  : ""}
              </span>
              <button
                type="button"
                className="cj-btn-del"
                disabled={busy}
                onClick={() => void onSupprimer(r.id)}
              >
                supprimer
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      {predictions.length > 0 ? (
        <ul className="cj-list">
          {predictions.slice(0, 8).map((p) => (
            <li key={p.id} className="cj-pred">
              <span className="cj-pred-txt">{p.contenu}</span>
              <span className="cj-pred-meta">
                échéance {formatDateFr(p.echeance)} {verdictBadge(p.verdict)}
              </span>
            </li>
          ))}
          {predictions.length > 8 ? (
            <li className="cj-more">
              et {predictions.length - 8} prédiction
              {predictions.length - 9 > 0 ? "s" : ""} plus anciennes
            </li>
          ) : null}
        </ul>
      ) : null}

      {regles.length === 0 && predictions.length === 0 ? (
        <p className="cj-empty">aucune règle ni prédiction : crée-en une.</p>
      ) : null}

      <details className="cj-form-toggle">
        <summary>nouvelle règle</summary>
        <form className="cj-form" onSubmit={onCreer}>
          <div className="cj-row">
            <label>
              si
              <input
                className="cj-in txt"
                value={metrique}
                onChange={(e) => setMetrique(e.target.value)}
                placeholder="cpu_pct"
                required
              />
              <select
                className="cj-in"
                value={op}
                onChange={(e) => setOp(e.target.value)}
              >
                {OPS.map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
              <input
                className="cj-in num"
                type="number"
                step="any"
                value={seuil}
                onChange={(e) => setSeuil(e.target.value)}
                required
              />
            </label>
          </div>
          <div className="cj-row">
            <select
              className="cj-in"
              value={kind}
              onChange={(e) => setKind(e.target.value as typeof kind)}
            >
              <option value="evenement">tracer un événement</option>
              <option value="predire">prédire (à vérifier)</option>
              <option value="tool">lancer un outil</option>
            </select>
          </div>
          {kind === "evenement" ? (
            <div className="cj-row">
              <input
                className="cj-in txt wide"
                value={evenement}
                onChange={(e) => setEvenement(e.target.value)}
                placeholder="charge détectée sur le serveur"
              />
            </div>
          ) : null}
          {kind === "tool" ? (
            <div className="cj-row">
              <input
                className="cj-in txt wide"
                value={toolName}
                onChange={(e) => setToolName(e.target.value)}
                placeholder="system_stats"
              />
            </div>
          ) : null}
          {kind === "predire" ? (
            <>
              <div className="cj-row">
                <input
                  className="cj-in txt wide"
                  value={prediction}
                  onChange={(e) => setPrediction(e.target.value)}
                  placeholder="la ram repassera sous 1 % dans 1 min"
                  required
                />
              </div>
              <div className="cj-row">
                <label>
                  vérifier dans
                  <input
                    className="cj-in num"
                    type="number" min={5}
                    value={delaiS}
                    onChange={(e) => setDelaiS(e.target.value)}
                  />
                  s
                </label>
                <label className="cj-chk">
                  <input
                    type="checkbox"
                    checked={avecVerif}
                    onChange={(e) => setAvecVerif(e.target.checked)}
                  />
                  vérification
                </label>
              </div>
              {avecVerif ? (
                <div className="cj-row">
                  <label>
                    <input
                      className="cj-in txt"
                      value={verifMetrique}
                      onChange={(e) => setVerifMetrique(e.target.value)}
                      placeholder="ram_pct"
                    />
                    &lt;
                    <input
                      className="cj-in num"
                      type="number" step="any"
                      value={verifSeuil}
                      onChange={(e) => setVerifSeuil(e.target.value)}
                    />
                    % (sinon verdict indéterminée)
                  </label>
                </div>
              ) : null}
            </>
          ) : null}
          <button type="submit" className="cj-btn" disabled={busy}>
            enregistrer la règle
          </button>
        </form>
      </details>
    </div>
  );
}
