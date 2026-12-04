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
  if (atom.value != null && atom.pred === "slot") {
    return `${sign} ${head} = ${atom.value}`;
  }
  return `${sign} ${head}`;
}

/** Popup bloquant : une action imaginée attend une décision. */
export function MondeProposalModal({ userId }: Props) {
  const [items, setItems] = useState<MondeProposal[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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
  if (!current) return null;

  async function onDecide(accept: boolean) {
    setBusy(true);
    try {
      await decideMondeProposal(current.id, accept, userId);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "échec");
    } finally {
      setBusy(false);
    }
  }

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
          Rien n'est écrit tant que vous n'avez pas choisi.
        </p>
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
