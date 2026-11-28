/** Parse déterministe des consignes atelier — strict, jamais de LLM. */

export type PrimKind =
  | "box"
  | "cylinder"
  | "sphere"
  | "cone"
  | "torus"
  | "wedge"
  | "bracket";

export type ConsigneCad =
  | { kind: "new"; prim: PrimKind; params: Record<string, number | string> }
  | { kind: "op"; op: string; params: Record<string, number | string> }
  | { kind: "undo" };

const SHAPE_MAP: Record<string, PrimKind> = {
  cube: "box",
  plaque: "box",
  boite: "box",
  boîte: "box",
  cylindre: "cylinder",
  cylinder: "cylinder",
  sphere: "sphere",
  sphère: "sphere",
  cone: "cone",
  cône: "cone",
  tore: "torus",
  torus: "torus",
  equerre: "bracket",
  équerre: "bracket",
  bracket: "bracket",
  coin: "wedge",
  wedge: "wedge",
};

function num(s: string): number {
  return Number(s.replace(",", "."));
}

/** Questions / calculs → ne jamais créer une pièce (même avec « créer »). */
function isNonModelingTalk(msg: string): boolean {
  return /(?:\b(?:calcul(?:e|er)?|aire|volume|p[eé]rim[eè]tre|formule|combien|pourquoi|c['’]est\s+quoi|explique|sera|serait|n[eé]cessaires?\s+pour)\b|\?)/i.test(
    msg,
  );
}

/** true si le message parle clairement de CAD atelier. */
export function looksLikeCadConsigne(msg: string): boolean {
  return /\b(?:cube|cylindre|cylinder|sph[eè]re|c[oô]ne|tore|plaque|bo[iî]te|[eé]querre|extrude|recul(?:e|er)|enfonc(?:e|er)|fillet|bevel|chamfer|chanfrein|pocket|inset|trou|hole|vissage|atelier|pi[eè]ce)\b|-?\d+(?:[.,]\d+)?\s*mm/i.test(
    msg,
  );
}

/**
 * Verbe de création explicite (pas « faire » / « pour créer » seuls).
 * Ex. « crée un cylindre… », « génère un cube… », « ajoute une plaque… »
 */
function hasCreateVerb(msg: string): boolean {
  return /(?:(?:^|[^\p{L}])(?:cr[eé]e[sz]?|cr[eé]er|g[eé]n[eè]re[sz]?|g[eé]n[eè]rer|ajoute[sz]?|ajouter|mod[eé]lise[sz]?|mod[eé]liser)\s+(?:un[e]?\s+|la\s+|l['’])?)|(?:nouvelle?\s+pi[eè]ce)|(?:fais(?:\s+moi)?\s+(?:un[e]?\s+)?(?:cube|cylindre|sph|c[oô]ne|tore|plaque|bo[iî]te|[eé]querre))/iu.test(
    msg,
  );
}

export function parseConsigneCad(msg: string): ConsigneCad | null {
  const m = msg.trim();
  if (!m) return null;

  if (/\b(?:annule|annuler|undo)\b/i.test(m) && !hasCreateVerb(m)) {
    return { kind: "undo" };
  }

  // Blabla math / question → jamais de pièce
  if (isNonModelingTalk(m)) {
    return null;
  }

  const shapeHit = m.match(
    /\b(cube|plaque|bo[iî]te|cylindre|cylinder|sph[eè]re|c[oô]ne|tore|[eé]querre|bracket|coin|wedge)\b/i,
  );

  const dims = m.match(
    /(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)\s*[x×*]\s*(\d+(?:[.,]\d+)?)/i,
  );
  const dia = m.match(
    /(?:[Øø]|diam(?:[eè]tre)?|diameter)\s*(?:de\s+|:=?\s*)?(\d+(?:[.,]\d+)?)/i,
  );
  const ray = m.match(/rayon\s*(?:de\s+|:=?\s*)?(\d+(?:[.,]\d+)?)/i);
  const haut = m.match(
    /(?:hauteur|height)\s*(?:de\s+|:=?\s*)?(\d+(?:[.,]\d+)?)/i,
  );

  // Création : verbe explicite + forme. Dims extraites si présentes.
  if (shapeHit && hasCreateVerb(m)) {
    const key = shapeHit[1].toLowerCase();
    const prim = SHAPE_MAP[key] || "box";
    const params: Record<string, number | string> = { kind: prim };
    if (dims) {
      params.sx = num(dims[1]);
      params.sy = num(dims[2]);
      params.sz = num(dims[3]);
    }
    if (dia) params.diameter = num(dia[1]);
    if (ray) params.radius = num(ray[1]);
    if (haut) params.height = num(haut[1]);
    return { kind: "new", prim, params };
  }

  const reculeHit = /\b(?:recul(?:e|er)|enfonc(?:e|er))\b/i.test(m);
  const opHit = m.match(
    /\b(extrude|extrusion|bossage|fillet|bevel|arrondi|chamfer|chanfrein|pocket|inset|poche|fraisage|vissage|trou|hole)\b/i,
  );
  if ((opHit || reculeHit) && !isNonModelingTalk(m)) {
    const raw = (opHit?.[1] || "extrude").toLowerCase();
    let op = "extrude";
    if (/fillet|bevel|arrondi/.test(raw)) op = "fillet";
    else if (/chamfer|chanfrein/.test(raw)) op = "chamfer";
    else if (/pocket|inset|poche|fraisage/.test(raw)) op = "pocket";
    else if (/vissage|trou|hole/.test(raw)) op = "hole";
    const params: Record<string, number | string> = {};
    const mm = m.match(/(-?\d+(?:[.,]\d+)?)\s*mm/i);
    if (mm) {
      let v = num(mm[1]);
      if (reculeHit && op === "extrude" && v > 0) v = -Math.abs(v);
      if (op === "fillet") params.radius = Math.abs(v);
      else if (op === "chamfer") params.length = Math.abs(v);
      else if (op === "extrude") params.distance = v;
      else if (op === "hole") params.diameter = Math.abs(v);
      else if (op === "pocket") {
        params.depth = Math.abs(v);
        params.inset = Math.abs(v);
      }
    } else if (reculeHit) {
      params.distance = -3;
    }
    const faceHit = m.match(
      /\bface\s+(top|bottom|front|back|left|right|haut|bas)\b/i,
    );
    if (faceHit) {
      const f = faceHit[1].toLowerCase();
      params.face = f === "haut" ? "top" : f === "bas" ? "bottom" : f;
    }
    return { kind: "op", op, params };
  }

  return null;
}
