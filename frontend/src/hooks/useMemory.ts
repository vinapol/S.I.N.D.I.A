import { useCallback, useEffect } from "react";
import { listCandidates, listFacts } from "../api/index";
import { listRelations } from "../api/relations";
import { wrapMemoryActions } from "./memoryWrap";
import { useMemoryState } from "./useMemoryState";

export function useMemory() {
  const s = useMemoryState();

  // Recharge tout : les filtres (historique / conflits seuls) changent les
  // arguments de listFacts. Le useEffect ci-dessous relance le refresh
  // à chaque changement de filtre.
  const refresh = useCallback(async () => {
    try {
      const [f, r, c] = await Promise.all([
        listFacts("moise", {
          conflit: s.factsFilter.onlyConflicts ? true : undefined,
          include_expired: s.factsFilter.includeExpired || undefined,
        }),
        listRelations(),
        listCandidates(),
      ]);
      if (f.ok && f.data) s.setFacts(f.data);
      if (r.ok && r.data) {
        s.setSubsets(r.data.subsets);
        s.setInstances(r.data.instances);
        s.setSetOps(r.data.set_ops ?? []);
        s.setDecls(r.data.decls ?? []);
        s.setPairs(r.data.pairs ?? []);
      }
      if (c.ok && c.data) s.setCandidates(c.data);
      s.setError(null);
    } catch (e) {
      s.setError(e instanceof Error ? e.message : String(e));
    }
  }, [s.factsFilter, s.setFacts, s.setSubsets, s.setInstances, s.setSetOps, s.setDecls, s.setPairs, s.setCandidates, s.setError]);

  useEffect(() => { void refresh(); }, [refresh]);

  async function run(fn: () => Promise<unknown>) {
    s.setBusy(true);
    try { await fn(); await refresh(); }
    catch (e) { s.setError(e instanceof Error ? e.message : String(e)); }
    finally { s.setBusy(false); }
  }

  return {
    facts: s.facts, subsets: s.subsets, instances: s.instances,
    setOps: s.setOps, decls: s.decls, pairs: s.pairs,
    candidates: s.candidates,
    factsFilter: s.factsFilter, setFactsFilter: s.setFactsFilter,
    error: s.error, busy: s.busy, refresh,
    ...wrapMemoryActions(run),
  };
}
