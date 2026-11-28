import { useCallback, useEffect } from "react";
import { listCandidates, listFacts } from "../api/index";
import { listRelations } from "../api/relations";
import { wrapMemoryActions } from "./memoryWrap";
import { useMemoryState } from "./useMemoryState";
import { DEFAULT_USER_ID } from "../lib/identity";

export function useMemory() {
  const s = useMemoryState();

  // Recharge tout : les filtres (historique / conflits seuls) changent les
  // arguments de listFacts. Le useEffect ci-dessous relance le refresh
  // à chaque changement de filtre / page candidates.
  const refresh = useCallback(async () => {
    try {
      const offset = s.candidatesPage * s.candidatesPageSize;
      const [f, r, c] = await Promise.all([
        listFacts(DEFAULT_USER_ID, {
          conflit: s.factsFilter.onlyConflicts ? true : undefined,
          include_expired: s.factsFilter.includeExpired || undefined,
          provenance: s.factsFilter.provenance || "all",
          q: s.factsFilter.q || undefined,
          sort: s.factsFilter.sort || "recent",
        }),
        listRelations(),
        listCandidates(DEFAULT_USER_ID, "pending", {
          limit: s.candidatesPageSize,
          offset,
        }),
      ]);
      if (f.ok && f.data) s.setFacts(f.data);
      if (r.ok && r.data) {
        s.setSubsets(r.data.subsets);
        s.setInstances(r.data.instances);
        s.setSetOps(r.data.set_ops ?? []);
        s.setDecls(r.data.decls ?? []);
        s.setPairs(r.data.pairs ?? []);
        s.setComposes(r.data.composes ?? []);
      }
      if (c.ok && c.data) {
        s.setCandidates(c.data);
        const total = c.total ?? c.data.length;
        s.setCandidatesTotal(total);
        // Si la page courante est vide alors qu'il reste des items, reculer
        const maxPage = Math.max(0, Math.ceil(total / s.candidatesPageSize) - 1);
        if (s.candidatesPage > maxPage) {
          s.setCandidatesPage(maxPage);
        }
      }
      s.setError(null);
    } catch (e) {
      s.setError(e instanceof Error ? e.message : String(e));
    }
  }, [
    s.factsFilter,
    s.candidatesPage,
    s.candidatesPageSize,
    s.setFacts,
    s.setSubsets,
    s.setInstances,
    s.setSetOps,
    s.setDecls,
    s.setPairs,
    s.setComposes,
    s.setCandidates,
    s.setCandidatesTotal,
    s.setCandidatesPage,
    s.setError,
  ]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  /** Recharge uniquement la file « À valider » (sans toucher au graphe). */
  const refreshCandidates = useCallback(async () => {
    try {
      const offset = s.candidatesPage * s.candidatesPageSize;
      const c = await listCandidates(DEFAULT_USER_ID, "pending", {
        limit: s.candidatesPageSize,
        offset,
      });
      if (c.ok && c.data) {
        s.setCandidates(c.data);
        const total = c.total ?? c.data.length;
        s.setCandidatesTotal(total);
        const maxPage = Math.max(0, Math.ceil(total / s.candidatesPageSize) - 1);
        if (s.candidatesPage > maxPage) {
          s.setCandidatesPage(maxPage);
        }
      }
    } catch (e) {
      s.setError(e instanceof Error ? e.message : String(e));
    }
  }, [
    s.candidatesPage,
    s.candidatesPageSize,
    s.setCandidates,
    s.setCandidatesTotal,
    s.setCandidatesPage,
    s.setError,
  ]);

  async function run(fn: () => Promise<unknown>) {
    s.setBusy(true);
    try {
      await fn();
      await refresh();
    } catch (e) {
      s.setError(e instanceof Error ? e.message : String(e));
    } finally {
      s.setBusy(false);
    }
  }

  function setCandidatesPage(page: number) {
    const maxPage = Math.max(
      0,
      Math.ceil(s.candidatesTotal / s.candidatesPageSize) - 1,
    );
    s.setCandidatesPage(Math.max(0, Math.min(page, maxPage)));
  }

  return {
    facts: s.facts,
    subsets: s.subsets,
    instances: s.instances,
    setOps: s.setOps,
    decls: s.decls,
    pairs: s.pairs,
    composes: s.composes,
    candidates: s.candidates,
    candidatesTotal: s.candidatesTotal,
    candidatesPage: s.candidatesPage,
    candidatesPageSize: s.candidatesPageSize,
    setCandidatesPage,
    factsFilter: s.factsFilter,
    setFactsFilter: s.setFactsFilter,
    error: s.error,
    busy: s.busy,
    refresh,
    refreshCandidates,
    ...wrapMemoryActions(run),
  };
}
