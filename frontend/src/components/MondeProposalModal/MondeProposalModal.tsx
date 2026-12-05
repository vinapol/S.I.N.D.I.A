import { useCallback, useEffect, useState } from "react";
import {
  decideMondeProposal,
  listMondeProposals,
  type MondeAtom,
  type MondeExpectedPassive,
  type MondeProposal,
  type MondeThresholdDetail,
} from "../../api/monde";
import "./MondeProposalModal.css";

type Props = { userId: string };

const CMP_FR: Record<string, string> = {
  lt: "<",
  le: "≤",
  gt: ">",
  ge: "≥",
  eq: "=",
  ne: "≠",
};

const SLOT_FR: Record<string, string> = {
  "machine.ram_pct": "RAM utilisée",
  "machine.cpu_pct": "CPU",
  "mail.pending_total": "mails en attente",
};

function thresholdOf(proposal: MondeProposal): MondeThresholdDetail | null {
  const fromExec = proposal.execution?.threshold;
  if (fromExec && (fromExec.action || fromExec.new != null)) return fromExec;
  const payload = proposal.execution?.payload;
  if (payload && (payload.action || payload.new != null)) {
    return {
      action: payload.action,
      tunable_key: payload.tunable_key ?? payload.tunable,
      slot: payload.slot,
      cmp: payload.cmp,
      old: payload.old,
      new: payload.new,
      n_ok_side: payload.n_ok_side,
      k_ok_side: payload.k_ok_side,
      n_other: payload.n_other,
      k_other: payload.k_other,
      n_trials: payload.n_trials,
      unit_fr: payload.unit_fr,
    };
  }
  const atom = proposal.add.find((a) => a.pred === "threshold");
  if (!atom || atom.args.length < 2) return null;
  return {
    action: atom.args[0],
    tunable_key: atom.args[1],
    cmp: atom.cmp ?? undefined,
    new: atom.value != null ? Number(atom.value) : null,
  };
}

function fmtCount(n: number | null | undefined): string {
  if (typeof n !== "number") return "—";
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

function sideRate(
  k: number | null | undefined,
  n: number | null | undefined,
): string {
  if (typeof k !== "number" || typeof n !== "number" || n <= 0) return "—";
  return `${Math.round((100 * k) / n)} % (${fmtCount(k)}/${fmtCount(n)})`;
}

function thresholdCondition(thr: MondeThresholdDetail): string {
  const slot = thr.slot ? SLOT_FR[thr.slot] ?? thr.slot : "slot";
  const op = CMP_FR[thr.cmp ?? "lt"] ?? thr.cmp ?? "<";
  const unit = thr.unit_fr ? ` ${thr.unit_fr}` : "";
  const old = thr.old == null ? "∅" : `${thr.old}${unit}`;
  const next = thr.new == null ? "?" : `${thr.new}${unit}`;
  return `${thr.action ?? "action"} si ${slot} ${op} ${old} → ${op} ${next}`;
}

function line(atom: MondeAtom, sign: string): string {
  const args = atom.args.join(", ");
  const head =
    atom.pred === "in" && atom.args.length === 2
      ? `${atom.args[0]} ∈ ${atom.args[1]}`
      : atom.pred === "subset" && atom.args.length === 2
        ? `${atom.args[0]} ⊆ ${atom.args[1]}`
        : atom.pred === "not_in" && atom.args.length === 2
          ? `${atom.args[0]} ∉ ${atom.args[1]}`
          : atom.pred === "link" && atom.args.length === 3
            ? `(${atom.args[1]}, ${atom.args[2]}) ∈ ${atom.args[0]}`
            : atom.pred === "slot" && atom.args.length === 1
              ? atom.args[0]
              : args
                ? `${atom.pred}(${args})`
                : atom.pred;
  if (atom.cmp && atom.cmp !== "eq") {
    const op: Record<string, string> = {
      gt: ">",
      ge: "≥",
      lt: "<",
      le: "≤",
      ne: "≠",
      range: "entre",
    };
    if (atom.cmp === "range") {
      return `${sign} ${head} entre ${atom.value} et ${atom.high}`;
    }
    return `${sign} ${head} ${op[atom.cmp] ?? atom.cmp} ${atom.value ?? ""}`;
  }
  if (
    atom.value != null &&
    (atom.pred === "slot" ||
      atom.pred === "file" ||
      atom.pred === "mail" ||
      atom.pred === "event" ||
      atom.pred === "report" ||
      atom.domain === "symbolic")
  ) {
    return `${sign} ${head} = ${atom.value}`;
  }
  return `${sign} ${head}`;
}

function pct(n: number | null | undefined): string {
  return typeof n === "number" ? `${Math.round(n * 100)} %` : "—";
}

function basisLabel(basis: string | null | undefined): string {
  if (!basis) return "inconnue";
  if (basis === "prior") return "a priori, pas assez d'historique";
  const n = /^stats\(n=(\d+)\)$/.exec(basis);
  return n ? `historique de ${n[1]} essai(s)` : basis;
}

/** Compte décru (oubli à 30 jours) affiché arrondi. */
function count(n: number | undefined): string {
  const v = n ?? 0;
  return Number.isInteger(v) ? String(v) : v.toFixed(1);
}

const VERDICT: Record<string, string> = {
  confirmed: "conforme",
  contradicted: "contredit",
  missing: "absent",
  unverifiable: "non vérifiable",
  drift_explained: "expliqué par la dérive",
};

const PASSIVE_KIND: Record<string, string> = {
  drift: "dérive",
  transition: "transition",
  ttl: "TTL",
  observation_only: "observation",
};

function horizonLabel(seconds: number | undefined): string {
  if (typeof seconds !== "number" || seconds <= 0) return "l'horizon";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h`;
  return `${Math.round(seconds / 86400)} j`;
}

function passiveLine(row: MondeExpectedPassive, horizonS: number | undefined): string {
  const head =
    row.pred === "slot" && row.args.length === 1
      ? SLOT_FR[row.args[0]] ?? row.args[0]
      : row.args.length
        ? `${row.pred}(${row.args.join(", ")})`
        : row.pred;
  const cur = row.current ?? "—";
  const exp = row.expected ?? "—";
  return `${head} : ${cur} → ≈ ${exp} d'ici ${horizonLabel(horizonS)}`;
}

/** Popup bloquant : une action imaginée attend une décision. */
export function MondeProposalModal({ userId }: Props) {
  const [items, setItems] = useState<MondeProposal[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [report, setReport] = useState<MondeProposal["outcome"] | null>(null);

  const refresh = useCallback(async () => {
    try {
      const rows = await listMondeProposals(userId);
      setItems(rows);
      setError("");
    } catch {
      /* backend absent : on n'ouvre pas une fausse alerte */
    }
  }, [userId]);

  useEffect(() => {
    void refresh();
    const id = window.setInterval(() => void refresh(), 4000);
    return () => window.clearInterval(id);
  }, [refresh]);

  const current = items[0];

  async function onDecide(accept: boolean) {
    if (!current) return;
    setBusy(true);
    try {
      const body = await decideMondeProposal(current.id, accept, userId);
      if (accept && body.outcome) setReport(body.outcome);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

  if (report) {
    const label =
      report.status === "success"
        ? "Réussi"
        : report.status === "partial"
          ? "Partiel"
          : report.status === "model_only"
            ? "Modèle seulement"
            : "Échec";
    const thresholdCheck = (report.checks ?? []).find((c) =>
      (c.slot ?? "").startsWith("threshold:"),
    );
    return (
      <div className="monde-backdrop" role="presentation">
        <div className="monde-dialog" role="alertdialog" aria-label="Résultat de l'action">
          <p className="monde-kicker">Résultat</p>
          <h2>{label}</h2>
          <p className="monde-lead">
            {report.real === false
              ? "Aucune commande n'a été lancée sur la machine."
              : "Le monde retient l'état observé, pas la valeur prédite."}
          </p>
          {thresholdCheck ? (
            <section className="monde-threshold">
              <h3>Seuil appliqué</h3>
              <p>
                {thresholdCheck.slot} = {thresholdCheck.observed ?? thresholdCheck.expected ?? "—"}
              </p>
            </section>
          ) : null}
          {report.comparison ? (
            <section className="monde-compare" data-class={report.comparison.class}>
              <h3>Prédiction vs réalité</h3>
              <p>
                <strong>{report.comparison.label ?? report.comparison.class}</strong>
                {typeof report.comparison.surprise_bits === "number"
                  ? ` · surprise ${report.comparison.surprise_bits.toFixed(2)} bit`
                  : ""}
                {report.comparison.p_success != null
                  ? ` · réussite estimée ${pct(report.comparison.p_success)}`
                  : ""}
              </p>
              {report.comparison.side_effects ? (
                <ul>
                  {(report.comparison.side_effect_atoms ?? []).map((atom, i) => (
                    <li key={`se-${i}`}>
                      {line(atom, atom.change === "removed" ? "−" : "+")} (effet non prévu)
                    </li>
                  ))}
                </ul>
              ) : report.comparison.side_effects_checked ? (
                <p className="monde-muted">Aucun effet non prévu.</p>
              ) : null}
              {(report.comparison.passive_changes ?? []).length > 0 ||
              (report.comparison.n_drift_explained ?? 0) > 0 ? (
                <div className="monde-passive">
                  <h4>Changements passifs (non imputés à l&apos;action)</h4>
                  {(report.comparison.n_drift_explained ?? 0) > 0 ? (
                    <p className="monde-muted">
                      {report.comparison.n_drift_explained} vérification(s) expliquée(s) par
                      la dérive
                    </p>
                  ) : null}
                  <ul>
                    {(report.comparison.passive_changes ?? []).map((ch, i) => (
                      <li key={`pc-${i}`}>
                        {(PASSIVE_KIND[ch.kind ?? ""] ?? ch.kind ?? "passif") +
                          " · " +
                          (ch.pred === "slot" && ch.args[0]
                            ? SLOT_FR[ch.args[0]] ?? ch.args[0]
                            : ch.args.join(", ") || ch.pred)}
                        {` : ${ch.before ?? "—"} → ${ch.after ?? "—"}`}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </section>
          ) : null}
          <ul>
            {(report.checks ?? []).map((c, i) => (
              <li key={i}>
                {c.effect === "delete" ? "retrait " : ""}
                {c.slot} : observé {c.observed ?? "—"}, attendu {c.cmp} {c.expected ?? ""}
                {c.verdict ? ` · ${VERDICT[c.verdict] ?? c.verdict}` : ""}
              </li>
            ))}
            {(report.sources ?? []).map((src, i) => (
              <li key={`src-${i}`}>
                {src.domain || "source"} : {src.url}
              </li>
            ))}
            {report.event_id ? <li>id événement : {report.event_id}</li> : null}
            {(report.notes ?? []).map((n, i) => (
              <li key={`n-${i}`}>{n}</li>
            ))}
          </ul>
          <div className="monde-actions">
            <button type="button" className="monde-accept" onClick={() => setReport(null)}>
              Fermer
            </button>
          </div>
        </div>
      </div>
    );
  }

  if (!current) return null;

  const threshold = current.name === "ajuster_seuil" ? thresholdOf(current) : null;

  return (
    <div className="monde-backdrop" role="presentation">
      <div
        className="monde-dialog"
        role="alertdialog"
        aria-labelledby="monde-proposal-title"
        aria-modal="true"
      >
        <p className="monde-kicker">
          Action en attente
          {items.length > 1 ? ` · 1 / ${items.length}` : ""}
        </p>
        <h2 id="monde-proposal-title">{current.name}</h2>
        <p className="monde-lead">
          {current.execution?.model_only
            ? "Modèle seulement : aucune commande machine."
            : "Rien n'est lancé tant que vous n'avez pas approuvé."}
        </p>
        {threshold ? (
          <section className="monde-threshold">
            <h3>Proposition de seuil</h3>
            <p>
              <strong>Action :</strong> {threshold.action ?? "—"}
            </p>
            <p>{thresholdCondition(threshold)}</p>
            <ul>
              <li>
                Côté condition : {sideRate(threshold.k_ok_side, threshold.n_ok_side)}
              </li>
              <li>
                Autre côté : {sideRate(threshold.k_other, threshold.n_other)}
              </li>
              <li>Essais : {fmtCount(threshold.n_trials)}</li>
            </ul>
            <p className="monde-muted">
              Modèle seulement : aucune commande n&apos;est lancée, seule la
              condition de l&apos;action change.
            </p>
          </section>
        ) : null}
        <section>
          <h3>Ce qui sera fait</h3>
          <ul>
            {(current.execution?.steps ?? []).map((step, i) => (
              <li key={`s-${i}`}>{step}</li>
            ))}
            {(current.execution?.steps ?? []).length === 0 ? <li>• voir le résumé</li> : null}
          </ul>
        </section>
        <section>
          <h3>Préconditions</h3>
          <ul>
            {(current.preconditions.length
              ? current.preconditions
              : []
            ).map((atom, i) => (
              <li key={`p-${i}`}>{line(atom, "•")}</li>
            ))}
            {current.preconditions.length === 0 ? <li>• aucune</li> : null}
          </ul>
        </section>
        <section>
          <h3>Effets</h3>
          <ul>
            {current.add.map((atom, i) => (
              <li key={`a-${i}`}>{line(atom, "+")}</li>
            ))}
            {current.delete.map((atom, i) => (
              <li key={`d-${i}`}>{line(atom, "−")}</li>
            ))}
            {current.add.length + current.delete.length === 0 ? (
              <li>• aucun</li>
            ) : null}
          </ul>
        </section>
        {current.prediction ? (
          <section className="monde-predict">
            <h3>Je m'attends à…</h3>
            <p className="monde-muted">
              Réussite estimée {pct(current.prediction.p_success)} · base :{" "}
              {basisLabel(current.prediction.basis)}
            </p>
            {current.prediction.stats ? (
              <p className="monde-muted">
                Réussi {count(current.prediction.stats.k_confirmed)}/
                {count(current.prediction.stats.n_model)} fois
                {(current.prediction.stats.k_partial ?? 0) > 0
                  ? ` (+${count(current.prediction.stats.k_partial)} partiel)`
                  : ""}{" "}
                · {count(current.prediction.stats.k_run_failed)} échec(s) d'exécution sur{" "}
                {count(current.prediction.stats.n_exec)} · refusée{" "}
                {count(current.prediction.stats.k_rejected)} fois
              </p>
            ) : null}
            <ul>
              {(current.prediction.expected_add ?? []).map((atom, i) => (
                <li key={`pa-${i}`}>
                  {line(atom, "+")} · {pct(atom.conf)}
                </li>
              ))}
              {(current.prediction.expected_remove ?? []).map((atom, i) => (
                <li key={`pr-${i}`}>
                  {line(atom, "−")} · {pct(atom.conf)}
                  {atom.kind === "derived" ? " (conséquence)" : ""}
                </li>
              ))}
              {(current.prediction.expected_derived ?? []).slice(0, 5).map((atom, i) => (
                <li key={`pd-${i}`}>
                  {line(atom, "→")} · {pct(atom.conf)} (conséquence)
                </li>
              ))}
              {(current.prediction.expected_derived ?? []).length > 5 ? (
                <li>
                  … et {(current.prediction.expected_derived ?? []).length - 5} autre(s)
                  conséquence(s)
                </li>
              ) : null}
              {(current.prediction.expected_passive ?? []).length > 0 ? (
                <>
                  <li className="monde-passive-label">Dérive attendue</li>
                  {(current.prediction.expected_passive ?? []).map((row, i) => (
                    <li key={`pp-${i}`}>{passiveLine(row, current.prediction?.horizon_s)}</li>
                  ))}
                </>
              ) : null}
              {(current.prediction.notes ?? []).map((n, i) => (
                <li key={`pn-${i}`}>{n}</li>
              ))}
            </ul>
          </section>
        ) : null}
        {error ? <p className="monde-error">{error}</p> : null}
        <div className="monde-actions">
          <button
            type="button"
            className="monde-reject"
            disabled={busy}
            onClick={() => void onDecide(false)}
          >
            Refuser
          </button>
          <button
            type="button"
            className="monde-accept"
            disabled={busy}
            onClick={() => void onDecide(true)}
          >
            Approuver
          </button>
        </div>
      </div>
    </div>
  );
}
