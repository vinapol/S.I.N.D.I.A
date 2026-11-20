import { useAppActions } from "./useAppActions";
import { useAppNav } from "./useAppNav";
import { useChatSend } from "./useChatSend";
import { useChatSession } from "./useChatSession";
import { useDocs } from "./useDocs";
import { useLibrary } from "./useLibrary";
import { useMemory } from "./useMemory";

export function useAppController() {
  const lib = useLibrary();
  const sess = useChatSession();
  const docs = useDocs(lib.refresh);
  const mem = useMemory();
  const chat = useChatSend({
    sessionId: sess.sessionId,
    setMessages: sess.setMessages,
    onDone: async () => { await lib.refresh(); await mem.refresh(); },
  });
  const actions = useAppActions({
    sessionId: sess.sessionId, adopt: sess.adopt,
    setMessages: () => sess.setMessages([]),
    previewDoc: docs.previewDoc, setPreviewDoc: docs.setPreviewDoc,
    closePreview: docs.closePreview, refresh: lib.refresh,
  });
  const nav = useAppNav({
    sessionId: sess.sessionId, adopt: sess.adopt,
    setMessages: sess.setMessages, setPendingFile: chat.setPendingFile,
    setInput: chat.setInput, loading: chat.loading, refresh: lib.refresh,
  });
  return {
    ...nav, sessions: lib.sessions, documents: lib.documents,
    sessionId: sess.sessionId, messages: sess.messages, chat, docs, mem, actions,
  };
}
