import { SET_OPS, type RelKind } from "./relKinds";

export type RelAddHandlers = {
  busy?: boolean;
  onSubset: (child: string, parent: string) => void;
  onInstance: (element: string, setName: string) => void;
  onSetOp: (result: string, op: string, left: string, right: string) => void;
  onDecl: (name: string, domain: string, codomain: string) => void;
  onPair: (rel: string, a: string, b: string) => void;
};

export function dispatchRelAdd(
  kind: RelKind,
  a: string,
  b: string,
  c: string,
  p: RelAddHandlers,
): boolean {
  const x = a.trim(), y = b.trim(), z = c.trim();
  if (!x || !y || p.busy) return false;
  if (kind === "subset") { p.onSubset(x, y); return true; }
  if (kind === "instance") { p.onInstance(x, y); return true; }
  if (SET_OPS.has(kind) && z) { p.onSetOp(x, kind, y, z); return true; }
  if (kind === "decl" && z) { p.onDecl(x, y, z); return true; }
  if (kind === "pair" && z) { p.onPair(x, y, z); return true; }
  return false;
}
