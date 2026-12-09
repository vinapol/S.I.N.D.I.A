import { useCallback, useEffect, useRef, useState } from "react";
import { getLlmUsage } from "../api/llmUsage";
import { newSessionId } from "../session";
import { useAppActions } from "./useAppActions";
import { useAppNav } from "./useAppNav";
import { useChatSend } from "./useChatSend";
import { useChatSession } from "./useChatSession";
import { useDocs } from "./useDocs";
import { useLibrary } from "./useLibrary";
import { useMemory } from "./useMemory";
import { useProjects } from "./useProjects";
import { DEFAULT_USER_ID } from "../lib/identity";

export function useAppController() {
  const projects = useProjects();
  const lib = useLibrary(projects.activeId);
  const sess = useChatSession();
  const docs = useDocs(lib.refresh);
  const mem = useMemory();
  /** Tokens API payants (Scaleway) — mois en cours. */
  const [tokenMonth, setTokenMonth] = useState(0);
  const [tokenLast, setTokenLast] = useState(0);

  const refreshUsage = useCallback(async () => {
    try {
      const u = await getLlmUsage(DEFAULT_USER_ID);
      if (u.ok) {
        setTokenMonth(
          Number(u.month?.total_tokens ?? u.today?.total_tokens) || 0,
        );
      }
    } catch {
      /* ignore */
    }
  }, []);

  const chat = useChatSend({
    sessionId: sess.sessionId,
    setMessages: sess.setMessages,
    projectId: projects.activeId,
    getOpenDoc: () => {
      const d = docs.previewDoc;
      if (!d?.id) return null;
      return {
        id: d.id,
        title: d.title,
        filename: d.filename || d.title || "document",
        body: d.text || undefined,
      };
    },
    onDone: async () => {
      await lib.refresh();
      await mem.refresh();
      await refreshUsage();
    },
    onDocumentsChanged: lib.refreshAfterDocCreate,
    onUsage: (u) => {
      const n = Number(u.total_tokens) || 0;
      if (n <= 0) {
        setTokenLast(0);
        return;
      }
      setTokenLast(n);
      setTokenMonth((t) => t + n);
    },
  });
  const actions = useAppActions({
    sessionId: sess.sessionId,
    adopt: sess.adopt,
    setMessages: () => sess.setMessages([]),
    previewDoc: docs.previewDoc,
    setPreviewDoc: docs.setPreviewDoc,
    closePreview: docs.closePreview,
    refresh: lib.refresh,
    refreshMemory: mem.refresh,
  });
  const nav = useAppNav({
    sessionId: sess.sessionId,
    adopt: sess.adopt,
    setMessages: sess.setMessages,
    setPendingFile: (f) => {
      chat.setPendingFile(f);
      if (f) chat.setPendingDoc(null);
    },
    setInput: chat.setInput,
    loading: chat.loading,
    refresh: lib.refresh,
  });

  useEffect(() => {
    void refreshUsage();
  }, [refreshUsage]);

  // Scope projet → historique exclusif (aussi si projet déjà actif au boot)
  const prevProject = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    const cur = projects.activeId;
    const isFirst = prevProject.current === undefined;
    if (!isFirst && prevProject.current === cur) return;
    prevProject.current = cur;

    // 1er load hors projet : garde la session LS, rafraîchit juste la liste
    if (isFirst && !cur) {
      void lib.refresh();
      return;
    }

    void (async () => {
      await lib.refresh();
      const listed = await (
        await import("../api/sessions")
      ).listSessions(DEFAULT_USER_ID, { projectId: cur });
      const nextId = listed.data?.[0]?.id;
      if (nextId) {
        if (nextId !== sess.sessionId) sess.adopt(nextId);
      } else {
        sess.adopt(newSessionId());
        sess.setMessages([]);
      }
      chat.setPendingFile(null);
      chat.setPendingDoc(null);
      chat.setInput("");
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projects.activeId]);

  return {
    ...nav,
    sessions: lib.sessions,
    documents: lib.documents,
    sessionId: sess.sessionId,
    messages: sess.messages,
    setMessages: sess.setMessages,
    chat,
    docs,
    mem,
    actions,
    projects,
    refresh: lib.refresh,
    tokenMonth,
    /** @deprecated alias — préférer tokenMonth (API payante / mois) */
    tokenToday: tokenMonth,
    tokenLast,
  };
}
