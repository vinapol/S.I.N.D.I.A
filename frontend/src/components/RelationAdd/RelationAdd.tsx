import { FormEvent, useState } from "react";
import { AccentButton } from "../AccentButton/AccentButton";
import { dispatchRelAdd, type RelAddHandlers } from "./dispatchRelAdd";
import { placeholders } from "./placeholders";
import { REL_KIND_LABELS, SET_OPS, type RelKind } from "./relKinds";
import "./RelationAdd.css";

type Props = RelAddHandlers & { busy?: boolean };

export function RelationAdd(p: Props) {
  const [kind, setKind] = useState<RelKind>("subset");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [c, setC] = useState("");
  const triple = SET_OPS.has(kind) || kind === "decl" || kind === "pair";
  const ph = placeholders(kind);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (dispatchRelAdd(kind, a, b, c, p)) {
      setA(""); setB(""); setC("");
    }
  }

  return (
    <form className={`rel-add${triple ? " rel-add-3" : ""}`} onSubmit={submit}>
      <select value={kind} onChange={(e) => setKind(e.target.value as RelKind)} disabled={p.busy}>
        {(Object.keys(REL_KIND_LABELS) as RelKind[]).map((k) => (
          <option key={k} value={k}>{REL_KIND_LABELS[k]}</option>
        ))}
      </select>
      <input value={a} onChange={(e) => setA(e.target.value)} placeholder={ph[0]} disabled={p.busy} />
      <input value={b} onChange={(e) => setB(e.target.value)} placeholder={ph[1]} disabled={p.busy} />
      {triple ? <input value={c} onChange={(e) => setC(e.target.value)} placeholder={ph[2]} disabled={p.busy} /> : null}
      <AccentButton type="submit" disabled={p.busy || !a.trim() || !b.trim() || (triple && !c.trim())}>
        Ajouter
      </AccentButton>
    </form>
  );
}
