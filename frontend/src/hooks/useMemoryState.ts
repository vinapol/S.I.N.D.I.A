import { useState } from "react";
import type {
  DeclRel,
  Fact,
  InstanceRel,
  PairRel,
  RelationCandidate,
  SetOpRel,
  SubsetRel,
} from "../api/index";

export function useMemoryState() {
  const [facts, setFacts] = useState<Fact[]>([]);
  const [subsets, setSubsets] = useState<SubsetRel[]>([]);
  const [instances, setInstances] = useState<InstanceRel[]>([]);
  const [setOps, setSetOps] = useState<SetOpRel[]>([]);
  const [decls, setDecls] = useState<DeclRel[]>([]);
  const [pairs, setPairs] = useState<PairRel[]>([]);
  const [candidates, setCandidates] = useState<RelationCandidate[]>([]);
  const [factsFilter, setFactsFilter] = useState<{ includeExpired: boolean; onlyConflicts: boolean }>({
    includeExpired: false,
    onlyConflicts: false,
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return {
    facts, setFacts, subsets, setSubsets, instances, setInstances,
    setOps, setSetOps, decls, setDecls, pairs, setPairs,
    candidates, setCandidates,
    factsFilter, setFactsFilter,
    error, setError, busy, setBusy,
  };
}
