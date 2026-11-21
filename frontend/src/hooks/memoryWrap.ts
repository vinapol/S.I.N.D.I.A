import { memoryActions as A } from "./memoryActions";

export function wrapMemoryActions(run: (fn: () => Promise<unknown>) => Promise<void>) {
  const w = <T extends unknown[]>(fn: (...a: T) => Promise<unknown>) =>
    (...a: T) => run(() => fn(...a));
  return {
    addFact: w(A.addFact), saveFact: w(A.saveFact), removeFact: w(A.removeFact),
    resolveFact: w(A.resolveFact),
    acceptCandidate: w(A.acceptCandidate), rejectCandidate: w(A.rejectCandidate),
    addSubset: w(A.addSubset), removeSubset: w(A.removeSubset),
    addInstance: w(A.addInstance), removeInstance: w(A.removeInstance),
    addSetOp: w(A.addSetOp), removeSetOp: w(A.removeSetOp),
    addDecl: w(A.addDecl), removeDecl: w(A.removeDecl),
    addPair: w(A.addPair), removePair: w(A.removePair),
  };
}
