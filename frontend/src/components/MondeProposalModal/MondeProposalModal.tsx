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
          <ul>
            {(report.checks ?? []).map((c, i) => (
              <li key={i}>
                {c.slot} : observé {c.observed ?? "—"}, attendu {c.cmp} {c.expected}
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
