import {
  createFact,
  decideCandidate,
  deleteFact,
  resolveFact,
  updateFact,
} from "../api/index";
import {
  createDecl,
  createInstance,
  createPair,
  createSetOp,
  createSubset,
  deleteDecl,
  deletePair,
  deleteSetOp,
  deleteSubset,
} from "../api/relations";
import { deleteInstance } from "../api/relationsDelete";

export const memoryActions = {
  addFact: (c: string) => createFact(c),
  saveFact: (id: string, c: string) => updateFact(id, c),
  removeFact: (id: string) => deleteFact(id),
  resolveFact: (id: string) => resolveFact(id),
  acceptCandidate: (id: string) => decideCandidate(id, true),
  rejectCandidate: (id: string) => decideCandidate(id, false),
  addSubset: (child: string, parent: string) => createSubset(child, parent),
  removeSubset: (child: string, parent: string) => deleteSubset(child, parent),
  addInstance: (el: string, set: string) => createInstance(el, set),
  removeInstance: (el: string, set: string) => deleteInstance(el, set),
  addSetOp: (result: string, op: string, left: string, right: string) =>
    createSetOp(result, op, left, right),
  removeSetOp: (result: string) => deleteSetOp(result),
  addDecl: (name: string, domain: string, codomain: string) =>
    createDecl(name, domain, codomain),
  removeDecl: (name: string) => deleteDecl(name),
  addPair: (rel: string, a: string, b: string) => createPair(rel, a, b),
  removePair: (rel: string, a: string, b: string) => deletePair(rel, a, b),
};
