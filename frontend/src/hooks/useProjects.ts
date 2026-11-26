import { useCallback, useEffect, useState } from "react";
import {
  activateProject,
  clearActiveProject,
  createProject,
  deleteProject,
  listProjects,
  type CodeProject,
  type ProjectKind,
} from "../api/exploration";

const LS_KEY = "sindia.activeProjectId";

export function useProjects() {
  const [projects, setProjects] = useState<CodeProject[]>([]);
  const [activeId, setActiveId] = useState<string | null>(() => {
    try {
      return localStorage.getItem(LS_KEY);
    } catch {
      return null;
    }
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const out = await listProjects();
      if (!out.ok) return;
      const list = out.projects || [];
      setProjects(list);
      const serverActive = list.find((p) => p.active)?.id ?? null;
      // Prefer server active; fall back to LS if still in list
      let next = serverActive;
      if (!next && activeId && list.some((p) => p.id === activeId)) {
        next = activeId;
      }
      if (next !== activeId) {
        setActiveId(next);
        try {
          if (next) localStorage.setItem(LS_KEY, next);
          else localStorage.removeItem(LS_KEY);
        } catch {
          /* ignore */
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [activeId]);

  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const active = projects.find((p) => p.id === activeId) || null;

  async function selectProject(id: string | null) {
    setBusy(true);
    setError(null);
    try {
      if (!id) {
        await clearActiveProject();
        setActiveId(null);
        try {
          localStorage.removeItem(LS_KEY);
        } catch {
          /* ignore */
        }
      } else {
        await activateProject(id);
        setActiveId(id);
        try {
          localStorage.setItem(LS_KEY, id);
        } catch {
          /* ignore */
        }
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function addProject(input: {
    name: string;
    kind: ProjectKind;
    description?: string;
    root_path?: string;
    stack?: string;
    activate?: boolean;
  }) {
    setBusy(true);
    setError(null);
    try {
      const out = await createProject(input);
      if (!out.ok) {
        setError(out.error || "création échouée");
        return out;
      }
      if (input.activate && out.project?.id) {
        setActiveId(out.project.id);
        try {
          localStorage.setItem(LS_KEY, out.project.id);
        } catch {
          /* ignore */
        }
      }
      await refresh();
      return out;
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setError(msg);
      return { ok: false as const, error: msg };
    } finally {
      setBusy(false);
    }
  }

  async function removeProject(id: string) {
    setBusy(true);
    setError(null);
    try {
      await deleteProject(id);
      if (activeId === id) {
        setActiveId(null);
        try {
          localStorage.removeItem(LS_KEY);
        } catch {
          /* ignore */
        }
      }
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return {
    projects,
    active,
    activeId,
    busy,
    error,
    refresh,
    selectProject,
    addProject,
    removeProject,
  };
}
