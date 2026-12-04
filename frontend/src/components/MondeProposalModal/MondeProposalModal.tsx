import { useCallback, useEffect, useState } from "react";
import {
  decideMondeProposal,
  listMondeProposals,
  type MondeAtom,
  type MondeProposal,
} from "../../api/monde";
import "./MondeProposalModal.css";

type Props = { userId: string };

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
};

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
