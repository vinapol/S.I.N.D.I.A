import { useMemo, useState } from "react";
import type { useMemory } from "../../hooks/useMemory";
import {
  createSubset,
  deleteSubset,
  createInstance,
} from "../../api/relations";
import { deleteInstance } from "../../api/relationsDelete";
import {
  createPair,
  deletePair,
  renameSymbol,
} from "../../api/relationsExtra";
import "./MemorySymbols.css";

type Mem = ReturnType<typeof useMemory>;

type Kind = "subset" | "instance" | "pair";

type RelRef = {
  kind: Kind;
  gauche: string;
  droite: string;
  rel: string;
};

const KIND_LABEL: Record<Kind, string> = {
  subset: "⊆",
  instance: "∈",
  pair: "R",
};

const KIND_OPTIONS: { value: Kind; label: string }[] = [
  { value: "subset", label: "sous-ensemble (A ⊆ B)" },
  { value: "instance", label: "élément (a ∈ B)" },
  { value: "pair", label: "relation (a R b)" },
];

// Casefold + sans accents pour la recherche côté client (les symboles du
// graphe sont déjà canonisés côté serveur).
function normRecherche(s: string): string {
  return s.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}

function relationsDe(sym: string, mem: Mem): RelRef[] {
  const refs: RelRef[] = [];
  for (const r of mem.subsets) {
    if (r.child === sym) refs.push({ kind: "subset", gauche: r.child, droite: r.parent, rel: "" });
    if (r.parent === sym) refs.push({ kind: "subset", gauche: r.child, droite: r.parent, rel: "" });
  }
  for (const r of mem.instances) {
    if (r.element === sym) refs.push({ kind: "instance", gauche: r.element, droite: r.set_name, rel: "" });
    if (r.set_name === sym) refs.push({ kind: "instance", gauche: r.element, droite: r.set_name, rel: "" });
  }
  for (const r of mem.pairs) {
    if (r.left_el === sym || r.right_el === sym)
      refs.push({ kind: "pair", gauche: r.left_el, droite: r.right_el, rel: r.rel_name });
    // le symbole est un NOM de relation (ensembles au sens R ⊆ A × B) :
    // lister chaque pair qui l'utilise
    else if (r.rel_name === sym)
      refs.push({ kind: "pair", gauche: r.left_el, droite: r.right_el, rel: r.rel_name });
  }
  for (const r of mem.setOps) {
    if (r.left === sym || r.right === sym || r.result === sym)
      refs.push({ kind: "pair", gauche: r.left, droite: r.right, rel: r.op });
  }
  for (const r of mem.decls) {
    if (r.name === sym || r.domain === sym || r.codomain === sym)
      refs.push({ kind: "pair", gauche: r.domain, droite: r.codomain, rel: r.name });
  }
  return refs;
}

function libelle(r: RelRef): string {
  if (r.kind === "subset") return `${r.gauche} ⊆ ${r.droite}`;
  if (r.kind === "instance") return `${r.gauche} ∈ ${r.droite}`;
  return `${r.gauche} —${r.rel || "…"}— ${r.droite}`;
}

/** Onglet « Éléments » (Phase 6) : liste des symboles du graphe, correction
 * d'orthographe (renommage partout) et changement de type par relation. */
export function MemorySymbols({ mem }: { mem: Mem }) {
  const [recherche, setRecherche] = useState("");
  const [selection, setSelection] = useState<string | null>(null);
  const [corrigé, setCorrigé] = useState("");
  const [busy, setBusy] = useState(false);
  const [erreur, setErreur] = useState("");

  const symboles = useMemo(() => {
    const noms = new Set<string>();
    for (const r of mem.subsets) { noms.add(r.child); noms.add(r.parent); }
    for (const r of mem.instances) { noms.add(r.element); noms.add(r.set_name); }
    for (const r of mem.pairs) { noms.add(r.rel_name); noms.add(r.left_el); noms.add(r.right_el); }
    for (const r of mem.setOps) { noms.add(r.result); noms.add(r.left); noms.add(r.right); }
    for (const r of mem.decls) { noms.add(r.name); noms.add(r.domain); noms.add(r.codomain); }
    noms.delete("");
    return [...noms].sort((a, b) => a.localeCompare(b, "fr"));
  }, [mem.subsets, mem.instances, mem.pairs, mem.setOps, mem.decls]);

  const affichés = useMemo(() => {
    const q = normRecherche(recherche.trim());
    if (!q) return symboles;
    return symboles.filter((s) => normRecherche(s).includes(q));
  }, [symboles, recherche]);

  const refs = useMemo(
    () => (selection ? relationsDe(selection, mem) : []),
    [selection, mem.subsets, mem.instances, mem.pairs, mem.setOps, mem.decls],
  );

  async function onRenomer() {
    if (!selection) return;
    const nouveau = corrigé.trim();
    if (!nouveau || nouveau === selection) return;
    setBusy(true);
    setErreur("");
    try {
      const r = await renameSymbol(selection, nouveau);
      setCorrigé("");
      setSelection(((r.data ?? {}).nouveau as string) ?? nouveau);
      await mem.refresh();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "échec du renommage");
    } finally {
      setBusy(false);
    }
  }

  async function onChangerType(r: RelRef, cible: Kind) {
    if (r.kind === cible) return;
    setBusy(true);
    setErreur("");
    try {
      // d'abord créer le nouveau type (rien ne se perd), puis retirer l'ancien
      if (cible === "subset") await createSubset(r.gauche, r.droite);
      else if (cible === "instance") await createInstance(r.gauche, r.droite);
      else await createPair(r.rel || "est", r.gauche, r.droite);
      if (r.kind === "subset") await deleteSubset(r.gauche, r.droite);
      else if (r.kind === "instance") await deleteInstance(r.gauche, r.droite);
      else await deletePair(r.rel, r.gauche, r.droite);
      await mem.refresh();
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "changement de type refusé");
    } finally {
      setBusy(false);
    }
  }

  const nRelations = (s: string) => relationsDe(s, mem).length;

  return (
    <div className="mem-sym">
      <input
        className="mem-sym-search"
        placeholder="rechercher un élément / ensemble…"
        value={recherche}
        onChange={(e) => setRecherche(e.target.value)}
      />
      {erreur ? <p className="mem-sym-erreur">{erreur}</p> : null}

      {selection === null ? (
        affichés.length === 0 ? (
          <p className="mem-sym-vide">
            aucun symbole dans le graphe{recherche ? " pour cette recherche" : ""}.
          </p>
        ) : (
          <ul className="mem-sym-list">
            {affichés.map((s) => (
              <li key={s}>
                <button
                  type="button"
                  className="mem-sym-item"
                  onClick={() => { setSelection(s); setCorrigé(s); }}
                >
                  <span className="mem-sym-nom">{s}</span>
                  <span className="mem-sym-count">
                    {nRelations(s)} relation{nRelations(s) > 1 ? "s" : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )
      ) : (
        <div className="mem-sym-detail">
          <button
            type="button"
            className="mem-sym-back"
            onClick={() => { setSelection(null); setCorrigé(""); setErreur(""); }}
          >
            ← tous les éléments
          </button>

          <form
            className="mem-sym-rename"
            onSubmit={(e) => { e.preventDefault(); void onRenomer(); }}
          >
            <label>
              corriger : « {selection} » en
              <input
                className="mem-sym-input"
                value={corrigé}
                onChange={(e) => setCorrigé(e.target.value)}
                placeholder={selection ?? ""}
              />
            </label>
            <button
              type="submit"
              className="mem-sym-btn"
              disabled={busy || corrigé.trim() === selection}
            >
              corriger partout
            </button>
          </form>

          <h3 className="mem-sym-subtitle">
            relations de « {selection} » ({refs.length})
          </h3>
          {refs.length === 0 ? (
            <p className="mem-sym-vide">aucune relation — le symbole ne vit que comme
              candidat en attente, le cas échéant.</p>
          ) : (
            <ul className="mem-sym-rels">
              {refs.map((r, i) => (
                <li key={`${r.kind}-${r.rel}-${r.gauche}-${r.droite}-${i}`} className="mem-sym-rel">
                  <span className="mem-sym-rel-kind">{KIND_LABEL[r.kind]}</span>
                  <span className="mem-sym-rel-txt">{libelle(r)}</span>
                  <select
                    className="mem-sym-rel-select"
                    value={r.kind}
                    disabled={busy}
                    onChange={(e) =>
                      void onChangerType(r, e.target.value as Kind)
                    }
                  >
                    {KIND_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
