import { useCallback, useEffect, useRef, useState } from "react";
import { listDocuments, listSessions } from "../api/index";
import type { DocumentSummary } from "../api/documents";
import type { SessionSummary } from "../api/sessions";
import { DEFAULT_USER_ID } from "../lib/identity";

const DOC_POLL_DELAYS_MS = [700, 2000] as const;

function sleep(ms: number) {
  return new Promise<void>((resolve) => {
    setTimeout(resolve, ms);
  });
}

export function useLibrary(projectId: string | null = null) {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const docPollGen = useRef(0);

  const refreshDocuments = useCallback(async () => {
    try {
      const d = await listDocuments();
      if (d.ok && d.data) setDocuments(d.data);
    } catch {
      /* API down */
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [s, d] = await Promise.all([
        listSessions(DEFAULT_USER_ID, { projectId }),
        listDocuments(),
      ]);
      if (s.ok && s.data) setSessions(s.data);
      if (d.ok && d.data) setDocuments(d.data);
    } catch {
      /* API down */
    }
  }, [projectId]);

  /**
   * Refresh immédiat + 1–2 polls légers (race post-save / latence liste).
   * Fire-and-forget : n’attend pas la fin des polls.
   */
  const refreshAfterDocCreate = useCallback(() => {
    const gen = ++docPollGen.current;
    void (async () => {
      await refreshDocuments();
      for (const ms of DOC_POLL_DELAYS_MS) {
        await sleep(ms);
        if (docPollGen.current !== gen) return;
        await refreshDocuments();
      }
    })();
  }, [refreshDocuments]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    return () => {
      docPollGen.current += 1;
    };
  }, []);

  return {
    sessions,
    documents,
    refresh,
    refreshDocuments,
    refreshAfterDocCreate,
  };
}
