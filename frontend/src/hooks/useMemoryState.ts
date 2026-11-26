import { useState } from "react";
import type {
  ComposeRel,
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
  const [composes, setComposes] = useState<ComposeRel[]>([]);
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
    provenance: "all", // tout (web/code/moi) — sinon les faits web restent invisibles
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
    composes,
    setComposes,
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
