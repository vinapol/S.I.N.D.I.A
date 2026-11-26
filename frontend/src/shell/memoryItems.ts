import type { DocumentSummary } from "../api/documents";
import type { Fact } from "../api/memoryTypes";
import {
  type ComposeRel,
  type DeclRel,
  type InstanceRel,
  type PairRel,
  type SetOpRel,
  type SubsetRel,
} from "../api/memoryTypes";
import { formatDateFr } from "../lib/dates";
import { formatBytes } from "../utils/format";

export type MemType =
  | "document"
  | "code"
  | "texte"
  | "mail-out"
  | "mail-in";

export type MemoryListItem = {
  id: string;
  kind: "doc" | "fact";
  type: MemType;
  title: string;
  path: string;
  sub: string;
  short: string;
  fact?: Fact;
  doc?: DocumentSummary;
};

export type RelationListItem = {
  id: string;
  title: string;
  path: string;
  sub: string;
  tags: string[];
  desc: string;
  /** Poids d'appartenance (instances ∈) */
  poids?: number;
};

export const TYPE_LABELS: Record<MemType, string> = {
  document: "Document",
  code: "Code",
  texte: "Texte",
  "mail-out": "À envoyer",
  "mail-in": "Reçu",
};

export const TYPE_SHORT: Record<MemType, string> = {
  document: "DOC",
  code: "CODE",
  texte: "TXT",
  "mail-out": "OUT",
  "mail-in": "IN",
};

const CODE_EXT = /\.(py|ts|tsx|js|jsx|rs|go|java|c|cpp|h|cs|rb|php|sh|sql|toml|yaml|yml|json)$/i;

function docType(doc: DocumentSummary): MemType {
  const name = doc.filename || doc.title || "";
  if (CODE_EXT.test(name) || (doc.mime_type || "").includes("python")) {
    return "code";
  }
  return "document";
}

function factType(fact: Fact): MemType {
  const tags = (fact.tags || []).map((t) => t.toLowerCase());
  const src = `${fact.source || ""} ${fact.provenance || ""}`.toLowerCase();
  const content = (fact.content || "").toLowerCase();
  const blob = `${tags.join(" ")} ${src} ${content.slice(0, 200)}`;
  if (
    tags.includes("mail-out") ||
    tags.includes("à-envoyer") ||
    tags.includes("a-envoyer") ||
    /mail.?out|brouillon.?mail|à envoyer/.test(blob)
  ) {
    return "mail-out";
  }
  if (
    tags.includes("mail-in") ||
    tags.includes("mail") ||
    tags.includes("reçu") ||
    tags.includes("recu") ||
    /mail.?in|email|slack/.test(blob)
  ) {
    return "mail-in";
  }
  return "texte";
}

export function buildMemoryItems(
  documents: DocumentSummary[],
  facts: Fact[],
): MemoryListItem[] {
  const docs: MemoryListItem[] = documents.map((doc) => {
    const type = docType(doc);
    return {
      id: `doc:${doc.id}`,
      kind: "doc" as const,
      type,
      title: doc.title || doc.filename,
      path: `docs/${doc.filename || doc.id}`,
      sub: [formatBytes(doc.byte_size), formatDateFr(doc.created_at)]
        .filter(Boolean)
        .join(" · "),
      short: TYPE_SHORT[type],
      doc,
    };
  });

  const texts: MemoryListItem[] = facts.map((fact) => {
    const type = factType(fact);
    const title =
      fact.content.trim().split("\n")[0]?.slice(0, 72) || "Fait mémoire";
    return {
      id: `fact:${fact.id}`,
      kind: "fact" as const,
      type,
      title,
      path: `mémoire/faits/${fact.id.slice(0, 8)}`,
      sub: [
        (fact.tags || []).slice(0, 2).join(", ") || "fait",
        formatDateFr(fact.updated_at || fact.created_at),
      ]
        .filter(Boolean)
        .join(" · "),
      short: TYPE_SHORT[type],
      fact,
    };
  });

  return [...docs, ...texts];
}

export function buildRelationItems(opts: {
  pairs: PairRel[];
  decls: DeclRel[];
  subsets: SubsetRel[];
  instances: InstanceRel[];
  setOps: SetOpRel[];
  composes?: ComposeRel[];
}): RelationListItem[] {
  const items: RelationListItem[] = [];

  opts.decls.forEach((d, i) => {
    items.push({
      id: `decl:${d.name}:${i}`,
      title: d.name,
      path: `relations/decls/${d.name}`,
      sub: `${d.domain} → ${d.codomain}`,
      tags: ["decl", d.domain, d.codomain].filter(Boolean),
      desc: `Déclaration ${d.name} : ${d.domain} → ${d.codomain}`,
    });
  });

  opts.pairs.forEach((p, i) => {
    items.push({
      id: `pair:${p.rel_name}:${p.left_el}:${p.right_el}:${i}`,
      title: `${p.left_el} ↔ ${p.right_el}`,
      path: `relations/pairs/${p.rel_name}`,
      sub: p.rel_name,
      tags: [p.rel_name, "pair"],
      desc: `Paire (${p.rel_name}) : ${p.left_el} — ${p.right_el}`,
    });
  });

  opts.subsets.forEach((s, i) => {
    items.push({
      id: `subset:${s.child}:${s.parent}:${i}`,
      title: `${s.child} ⊆ ${s.parent}`,
      path: `relations/subsets/${s.child}`,
      sub: "Sous-ensemble",
      tags: ["subset"],
      desc: `${s.child} est un sous-ensemble de ${s.parent}`,
    });
  });

  const instancesSorted = [...opts.instances].sort(
    (a, b) =>
      (b.poids ?? 1) - (a.poids ?? 1) ||
      a.element.localeCompare(b.element) ||
      a.set_name.localeCompare(b.set_name),
  );
  // Instances d'abord (poids visibles) — c'est ce qu'on apprend (mail, etc.)
  const instItems: RelationListItem[] = instancesSorted.map((inst, i) => {
    const p =
      typeof inst.poids === "number" && Number.isFinite(inst.poids)
        ? Math.round(inst.poids * 100) / 100
        : 1;
    return {
      id: `inst:${inst.element}:${inst.set_name}:${i}`,
      title: `${inst.element} ∈ ${inst.set_name}`,
      path: `relations/instances/${inst.element}`,
      sub: `Poids ×${p.toFixed(2)} · ${inst.set_name}`,
      tags: ["instance", inst.set_name, `×${p.toFixed(2)}`],
      desc: `${inst.element} appartient à ${inst.set_name} avec un poids ${p.toFixed(2)} (renforcé par l’apprentissage).`,
      poids: p,
    };
  });

  opts.setOps.forEach((op, i) => {
    items.push({
      id: `setop:${op.result}:${i}`,
      title: `${op.result} = ${op.left} ${op.op} ${op.right}`,
      path: `relations/setops/${op.result}`,
      sub: op.op,
      tags: ["set-op", op.op],
      desc: `Opération d’ensembles : ${op.result} := ${op.left} ${op.op} ${op.right}`,
    });
  });

  const composeSorted = [...(opts.composes ?? [])].sort(
    (a, b) =>
      (b.poids ?? 1) - (a.poids ?? 1) ||
      a.left_el.localeCompare(b.left_el) ||
      a.right_el.localeCompare(b.right_el),
  );
  const composeItems: RelationListItem[] = composeSorted.map((c, i) => {
    const p =
      typeof c.poids === "number" && Number.isFinite(c.poids)
        ? Math.round(c.poids * 100) / 100
        : 1;
    return {
      id: `compose:${c.left_el}:${c.right_el}:${c.result}:${i}`,
      title: `${c.left_el} ∪ ${c.right_el} ⇒ ${c.result}`,
      path: `relations/composes/${c.result}`,
      sub: `Poids ×${p.toFixed(2)} · compose`,
      tags: ["compose", `×${p.toFixed(2)}`],
      desc: `Composition ${c.left_el} ∪ ${c.right_el} implique ${c.result} (poids ${p.toFixed(2)}).`,
      poids: p,
    };
  });

  return [...instItems, ...composeItems, ...items];
}
