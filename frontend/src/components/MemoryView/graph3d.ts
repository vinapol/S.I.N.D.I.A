import type { DeclRel, InstanceRel, PairRel, SetOpRel, SubsetRel } from "../../api/memoryTypes";

export type GraphNode = {
  id: string;
  kind: "set" | "element" | "pair";
  color: string;
};

export type GraphLink = {
  source: string;
  target: string;
  kind: "instance" | "subset" | "op" | "decl" | "pair";
  derived?: boolean;
  label?: string;
};

export type Graph3DData = { nodes: GraphNode[]; links: GraphLink[] };

export type DerivedPayload = {
  ok?: boolean;
  subsets?: [string, string][];
  instances?: [string, string][];
  pairs?: [string, string][];
};

const COLORS = {
  set: "#7fb4ff",
  element: "#ffc46b",
  pair: "#c792ea",
  linkStored: "#5a6b82",
  linkDerived: "#48a37a",
  linkOp: "#e5734a",
};

const OP_GLYPH: Record<string, string> = {
  union: "∪",
  intersection: "∩",
  difference: "∖",
  product: "×",
};

function keyPair(a: string, b: string) {
  return `${a}\u0000${b}`;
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
  const nodes = new Map<string, GraphNode>();

  function addNode(id: string, kind: GraphNode["kind"]) {
    if (id && !nodes.has(id)) {
      nodes.set(id, { id, kind, color: COLORS[kind] });
    }
  }

  const storedInstances = new Set<string>();
  const storedSubsets = new Set<string>();

  for (const i of rel.instances) {
    addNode(i.element, "element");
    addNode(i.set_name, "set");
    storedInstances.add(keyPair(i.element, i.set_name));
  }
  for (const s of rel.subsets) {
    addNode(s.child, "set");
    addNode(s.parent, "set");
    storedSubsets.add(keyPair(s.child, s.parent));
  }
  for (const o of rel.setOps) {
    addNode(o.result, "set");
    addNode(o.left, "set");
    addNode(o.right, "set");
  }
  for (const d of rel.decls) {
    addNode(d.name, "set");
    addNode(d.domain, "set");
    addNode(d.codomain, "set");
  }
  for (const p of rel.pairs) {
    addNode(p.rel_name, "set");
    addNode(p.left_el, "element");
    addNode(p.right_el, "element");
  }

  const links: GraphLink[] = [];

  for (const i of rel.instances) {
    links.push({ source: i.element, target: i.set_name, kind: "instance" });
  }
  for (const s of rel.subsets) {
    links.push({ source: s.child, target: s.parent, kind: "subset" });
  }
  for (const o of rel.setOps) {
    const glyph = OP_GLYPH[o.op] ?? o.op;
    links.push({ source: o.result, target: o.left, kind: "op", label: glyph });
    links.push({ source: o.result, target: o.right, kind: "op", label: glyph });
  }
  for (const d of rel.decls) {
    links.push({ source: d.name, target: d.domain, kind: "decl", label: "A" });
    links.push({ source: d.name, target: d.codomain, kind: "decl", label: "B" });
  }
  for (const p of rel.pairs) {
    links.push({ source: p.left_el, target: p.right_el, kind: "pair", label: p.rel_name });
  }

  // déductions (fermeture) → liens en pointillés verts, une seule fois
  const seenDerived = new Set<string>();
  for (const [el, set] of derived?.instances ?? []) {
    addNode(el, "element");
    addNode(set, "set");
    const k = keyPair(el, set);
    if (!storedInstances.has(k) && !seenDerived.has(k)) {
      seenDerived.add(k);
      links.push({ source: el, target: set, kind: "instance", derived: true, label: "∈ (déduit)" });
    }
  }
  seenDerived.clear();
  for (const [child, parent] of derived?.subsets ?? []) {
    addNode(child, "set");
    addNode(parent, "set");
    const k = keyPair(child, parent);
    if (!storedSubsets.has(k) && !seenDerived.has(k)) {
      seenDerived.add(k);
      links.push({ source: child, target: parent, kind: "subset", derived: true, label: "⊆ (déduit)" });
    }
  }

  return { nodes: [...nodes.values()], links };
}
