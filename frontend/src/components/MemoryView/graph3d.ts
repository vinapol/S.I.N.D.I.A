import type { DeclRel, InstanceRel, PairRel, SetOpRel, SubsetRel } from "../../api/memoryTypes";

/** Domaine sémantique d'un nœud (pour la couleur). */
export type NodeDomain = "ensemble" | "monde" | "code" | "relation" | "mixte";

export type GraphNode = {
  id: string;
  kind: "set" | "element" | "pair";
  domain: NodeDomain;
  color: string;
};

export type GraphLink = {
  source: string;
  target: string;
  kind: "instance" | "subset" | "op" | "decl" | "pair";
  derived?: boolean;
  label?: string;
  domain?: NodeDomain;
};

export type Graph3DData = { nodes: GraphNode[]; links: GraphLink[] };

export type DerivedPayload = {
  ok?: boolean;
  subsets?: [string, string][];
  instances?: [string, string][];
  pairs?: [string, string][];
};

export const DOMAIN_COLORS: Record<NodeDomain, string> = {
  ensemble: "#7fb4ff", // ⊆ / structure
  monde: "#ffc46b", // faits / ∈ monde
  code: "#3ddc97", // exploration code
  relation: "#c792ea", // nom de R
  mixte: "#ff8fab", // code + monde
};

export const LINK_COLORS = {
  stored: "#5a6b82",
  derived: "#48a37a",
  op: "#e5734a",
  code: "#2a9d6a",
  monde: "#c4893a",
};

const OP_GLYPH: Record<string, string> = {
  union: "∪",
  intersection: "∩",
  difference: "∖",
  product: "×",
};

const CODE_RELS = new Set([
  "importe",
  "definit_fonction",
  "definit_methode",
]);

function keyPair(a: string, b: string) {
  return `${a}\u0000${b}`;
}

function normRel(rel: string): string {
  return rel.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

function isCodeRel(rel: string): boolean {
  return CODE_RELS.has(normRel(rel));
}

function resolveDomain(flags: {
  ensemble?: boolean;
  monde?: boolean;
  code?: boolean;
  relation?: boolean;
}): NodeDomain {
  const { ensemble, monde, code, relation } = flags;
  if (relation && !monde && !ensemble) return "relation";
  if (code && monde) return "mixte";
  if (code) return "code";
  if (monde) return "monde";
  if (ensemble) return "ensemble";
  if (relation) return "relation";
  return "monde";
}

/** Construit nœuds + liens pour la 3D : assertions stockées + fermeture dérivée. */
export function buildGraph3D(
  rel: {
    subsets: SubsetRel[];
    instances: InstanceRel[];
    setOps: SetOpRel[];
    decls: DeclRel[];
    pairs: PairRel[];
  },
  derived: DerivedPayload | null,
): Graph3DData {
  type Flags = {
    kind: GraphNode["kind"];
    ensemble?: boolean;
    monde?: boolean;
    code?: boolean;
    relation?: boolean;
  };
  const flags = new Map<string, Flags>();

  function touch(
    id: string,
    kind: GraphNode["kind"],
    mark: Partial<Omit<Flags, "kind">>,
  ) {
    if (!id) return;
    const cur = flags.get(id) ?? { kind };
    // set gagne sur element si les deux apparaissent
    if (kind === "set" || cur.kind !== "set") cur.kind = kind;
    if (mark.ensemble) cur.ensemble = true;
    if (mark.monde) cur.monde = true;
    if (mark.code) cur.code = true;
    if (mark.relation) cur.relation = true;
    flags.set(id, cur);
  }

  const storedInstances = new Set<string>();
  const storedSubsets = new Set<string>();

  for (const i of rel.instances) {
    touch(i.element, "element", { monde: true });
    touch(i.set_name, "set", { ensemble: true, monde: true });
    storedInstances.add(keyPair(i.element, i.set_name));
  }
  for (const s of rel.subsets) {
    touch(s.child, "set", { ensemble: true, monde: true });
    touch(s.parent, "set", { ensemble: true, monde: true });
    storedSubsets.add(keyPair(s.child, s.parent));
  }
  for (const o of rel.setOps) {
    touch(o.result, "set", { ensemble: true });
    touch(o.left, "set", { ensemble: true });
    touch(o.right, "set", { ensemble: true });
  }
  for (const d of rel.decls) {
    touch(d.name, "set", { relation: true });
    touch(d.domain, "set", { ensemble: true });
    touch(d.codomain, "set", { ensemble: true });
  }
  for (const p of rel.pairs) {
    const code = isCodeRel(p.rel_name);
    touch(p.rel_name, "set", { relation: true, ...(code ? { code: true } : { monde: true }) });
    touch(p.left_el, "element", code ? { code: true } : { monde: true });
    touch(p.right_el, "element", code ? { code: true } : { monde: true });
  }

  const links: GraphLink[] = [];

  for (const i of rel.instances) {
    links.push({
      source: i.element,
      target: i.set_name,
      kind: "instance",
      domain: "monde",
    });
  }
  for (const s of rel.subsets) {
    links.push({
      source: s.child,
      target: s.parent,
      kind: "subset",
      domain: "ensemble",
    });
  }
  for (const o of rel.setOps) {
    const glyph = OP_GLYPH[o.op] ?? o.op;
    links.push({
      source: o.result,
      target: o.left,
      kind: "op",
      label: glyph,
      domain: "ensemble",
    });
    links.push({
      source: o.result,
      target: o.right,
      kind: "op",
      label: glyph,
      domain: "ensemble",
    });
  }
  for (const d of rel.decls) {
    links.push({
      source: d.name,
      target: d.domain,
      kind: "decl",
      label: "A",
      domain: "relation",
    });
    links.push({
      source: d.name,
      target: d.codomain,
      kind: "decl",
      label: "B",
      domain: "relation",
    });
  }
  for (const p of rel.pairs) {
    const code = isCodeRel(p.rel_name);
    links.push({
      source: p.left_el,
      target: p.right_el,
      kind: "pair",
      label: p.rel_name,
      domain: code ? "code" : "monde",
    });
  }

  const seenDerived = new Set<string>();
  for (const [el, set] of derived?.instances ?? []) {
    touch(el, "element", { monde: true });
    touch(set, "set", { ensemble: true, monde: true });
    const k = keyPair(el, set);
    if (!storedInstances.has(k) && !seenDerived.has(k)) {
      seenDerived.add(k);
      links.push({
        source: el,
        target: set,
        kind: "instance",
        derived: true,
        label: "∈ (déduit)",
        domain: "monde",
      });
    }
  }
  seenDerived.clear();
  for (const [child, parent] of derived?.subsets ?? []) {
    touch(child, "set", { ensemble: true, monde: true });
    touch(parent, "set", { ensemble: true, monde: true });
    const k = keyPair(child, parent);
    if (!storedSubsets.has(k) && !seenDerived.has(k)) {
      seenDerived.add(k);
      links.push({
        source: child,
        target: parent,
        kind: "subset",
        derived: true,
        label: "⊆ (déduit)",
        domain: "ensemble",
      });
    }
  }

  const nodes: GraphNode[] = [];
  for (const [id, f] of flags) {
    const domain = resolveDomain(f);
    nodes.push({
      id,
      kind: f.kind,
      domain,
      color: DOMAIN_COLORS[domain],
    });
  }

  return { nodes, links };
}
