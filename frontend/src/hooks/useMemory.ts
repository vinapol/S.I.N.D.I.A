import { useCallback, useEffect } from "react";
import { listFacts } from "../api/index";
import { listRelations } from "../api/relations";
import { wrapMemoryActions } from "./memoryWrap";
import { useMemoryState } from "./useMemoryState";

export function useMemory() {
  const s = useMemoryState();

  const refresh = useCallback(async () => {
    try {
      const [f, r] = await Promise.all([listFacts(), listRelations()]);
      if (f.ok && f.data) s.setFacts(f.data);
      if (r.ok && r.data) {
        s.setSubsets(r.data.subsets);
        s.setInstances(r.data.instances);
        s.setSetOps(r.data.set_ops ?? []);
        s.setDecls(r.data.decls ?? []);
        s.setPairs(r.data.pairs ?? []);
      }
      s.setError(null);
    } catch (e) {
      s.setError(e instanceof Error ? e.message : String(e));
    }
  }, [s.setFacts, s.setSubsets, s.setInstances, s.setSetOps, s.setDecls, s.setPairs, s.setError]);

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
    error: s.error, busy: s.busy, refresh,
    ...wrapMemoryActions(run),
  };
}
