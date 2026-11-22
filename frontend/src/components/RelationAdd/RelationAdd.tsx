import { FormEvent, useState } from "react";
import { AccentButton } from "../AccentButton/AccentButton";
import { dispatchRelAdd, type RelAddHandlers } from "./dispatchRelAdd";
import { placeholders } from "./placeholders";
import { REL_KIND_LABELS, SET_OPS, normSymbolFr, type RelKind } from "./relKinds";
import "./RelationAdd.css";

type Props = RelAddHandlers & { busy?: boolean; relationNames?: string[] };

export function RelationAdd(p: Props) {
  const [kind, setKind] = useState<RelKind>("subset");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [c, setC] = useState("");
  const [erreur, setErreur] = useState("");
  const triple = SET_OPS.has(kind) || kind === "decl" || kind === "pair";
  const ph = placeholders(kind);

  // (a,b) ∈ R : R doit être une relation DÉJÀ EXISTANTE (déclarée via
  // « R ⊆ A × B » ou déjà utilisée par un pair) — pas de nom libre.
  const nomsRel = (p.relationNames ?? [])
    .slice()
    .sort((x, y) => x.localeCompare(y, "fr"));
  const relBloquee = kind === "pair" && nomsRel.length === 0;

  function rValide(r: string): boolean {
    if (kind !== "pair") return true;
    return nomsRel.some((n) => normSymbolFr(n) === normSymbolFr(r));
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    setErreur("");
    if (!rValide(a.trim())) {
      setErreur(
        `relation « ${a.trim()} » inconnue — choisis R dans la liste, ou déclare-la d'abord (R ⊆ A × B)`,
      );
      return;
    }
    if (dispatchRelAdd(kind, a, b, c, p)) {
      setA(""); setB(""); setC("");
    }
  }

  return (
    <form className={`rel-add${triple ? " rel-add-3" : ""}`} onSubmit={submit}>
      <select
        value={kind}
        onChange={(e) => { setKind(e.target.value as RelKind); setErreur(""); }}
        disabled={p.busy}
      >
        {(Object.keys(REL_KIND_LABELS) as RelKind[]).map((k) => (
          <option key={k} value={k}>{REL_KIND_LABELS[k]}</option>
        ))}
      </select>
      {kind === "pair" ? (
        <select
          value={a}
          onChange={(e) => setA(e.target.value)}
          disabled={p.busy || relBloquee}
          title={relBloquee ? "déclare d'abord une relation (R ⊆ A × B)" : undefined}
        >
          <option value="">— choisir R —</option>
          {nomsRel.map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      ) : (
        <input value={a} onChange={(e) => setA(e.target.value)} placeholder={ph[0]} disabled={p.busy} />
      )}
      <input value={b} onChange={(e) => setB(e.target.value)} placeholder={ph[1]} disabled={p.busy} />
      {triple ? (
        relBloquee ? (
          <input value="" placeholder="déclare d'abord R ⊆ A × B" disabled />
        ) : (
          <input
            value={c}
            onChange={(e) => setC(e.target.value)}
            placeholder={ph[2]}
            disabled={p.busy}
          />
        )
      ) : null}
      <AccentButton type="submit" disabled={p.busy || !a.trim() || !b.trim() || (triple && !c.trim())}>
        Ajouter
      </AccentButton>
      {erreur ? (
        <p className="rel-add-err" role="alert">{erreur}</p>
      ) : null}
    </form>
  );
}
