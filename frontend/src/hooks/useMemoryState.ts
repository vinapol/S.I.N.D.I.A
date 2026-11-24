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
import { CANDIDATES_PAGE_SIZE } from "../api/candidates";

export function useMemoryState() {
  const [facts, setFacts] = useState<Fact[]>([]);
  const [subsets, setSubsets] = useState<SubsetRel[]>([]);
  const [instances, setInstances] = useState<InstanceRel[]>([]);
  const [setOps, setSetOps] = useState<SetOpRel[]>([]);
  const [decls, setDecls] = useState<DeclRel[]>([]);
  const [pairs, setPairs] = useState<PairRel[]>([]);
  const [candidates, setCandidates] = useState<RelationCandidate[]>([]);
  const [candidatesTotal, setCandidatesTotal] = useState(0);
  const [candidatesPage, setCandidatesPage] = useState(0); // 0-indexed
  const [candidatesPageSize] = useState(CANDIDATES_PAGE_SIZE);
  const [factsFilter, setFactsFilter] = useState<{
    includeExpired: boolean;
    onlyConflicts: boolean;
    provenance: string;
    q: string;
    sort: "recent" | "confidence";
  }>({
    includeExpired: false,
    onlyConflicts: false,
    provenance: "user", // « Moi » par défaut — souvenirs personnels
    q: "",
    sort: "recent",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return {
    facts,
    setFacts,
    subsets,
    setSubsets,
    instances,
    setInstances,
    setOps,
    setSetOps,
    decls,
    setDecls,
    pairs,
    setPairs,
    candidates,
    setCandidates,
    candidatesTotal,
    setCandidatesTotal,
    candidatesPage,
    setCandidatesPage,
    candidatesPageSize,
    factsFilter,
    setFactsFilter,
    error,
    setError,
    busy,
    setBusy,
  };
}
