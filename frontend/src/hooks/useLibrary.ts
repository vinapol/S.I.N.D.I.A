import { useCallback, useEffect, useState } from "react";
import { listDocuments, listSessions } from "../api/index";
import type { DocumentSummary } from "../api/documents";
import type { SessionSummary } from "../api/sessions";

export function useLibrary(projectId: string | null = null) {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);

  const refresh = useCallback(async () => {
    try {
      const [s, d] = await Promise.all([
        listSessions("moise", { projectId }),
        listDocuments(),
      ]);
      if (s.ok && s.data) setSessions(s.data);
      if (d.ok && d.data) setDocuments(d.data);
    } catch {
      /* API down */
    }
  }, [projectId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { sessions, documents, refresh };
}
