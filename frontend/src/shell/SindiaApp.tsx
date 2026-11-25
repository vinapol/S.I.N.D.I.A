import { useEffect, useMemo, useRef, useState } from "react";
import type { useAppController } from "../hooks/useAppController";
import {
  extractArtifactsFromMessages,
  type WorkspaceArtifact,
} from "../utils/fences";
import { ChatPanel } from "./ChatPanel";
import { WorkspacePanel } from "./WorkspacePanel";

type Ctrl = ReturnType<typeof useAppController>;

export function SindiaApp({ a }: { a: Ctrl }) {
  const [inboxArts, setInboxArts] = useState<WorkspaceArtifact[]>([]);
  const [focusArtId, setFocusArtId] = useState<string | null>(null);
  const [focusNonce, setFocusNonce] = useState(0);
  const prevMsgLen = useRef(a.messages.length);

  const artifacts = useMemo(() => {
    const fromChat = extractArtifactsFromMessages(a.messages);
    const chatIds = new Set(fromChat.map((x) => x.id));
    return [
      ...inboxArts.filter((x) => !chatIds.has(x.id)),
      ...fromChat,
    ];
  }, [a.messages, inboxArts]);

  function addArtifact(art: WorkspaceArtifact) {
    setInboxArts((prev) => [art, ...prev.filter((x) => x.id !== art.id)]);
  }

  function askSindia(prompt: string) {
    a.chat.setInput(prompt);
  }

  function openMailWorkspace(artifactId: string) {
    setFocusArtId(artifactId);
    setFocusNonce((n) => n + 1);
  }

  // Nouveau brouillon ```mail → ouvre automatiquement le Workspace
  useEffect(() => {
    if (a.chat.loading) return;
    const len = a.messages.length;
    if (len <= prevMsgLen.current) {
      prevMsgLen.current = len;
      return;
    }
    prevMsgLen.current = len;
    const last = [...a.messages].reverse().find((m) => m.role === "assistant");
    if (!last) return;
    const mail = extractArtifactsFromMessages([last]).find(
      (x) => x.kind === "mail",
    );
    if (mail) openMailWorkspace(mail.id);
  }, [a.messages, a.chat.loading]);

  return (
    <div className="app" id="app">
      <WorkspacePanel
        documents={a.documents}
        mem={a.mem}
        artifacts={artifacts}
        previewDoc={a.docs.previewDoc}
        docBusy={a.docs.docBusy}
        docError={a.docs.docError}
        onOpenDoc={(d) => void a.docs.openDoc(d)}
        onClosePreview={a.docs.closePreview}
        onAddArtifact={addArtifact}
        onAskSindia={askSindia}
        focusArtifactId={focusArtId}
        focusNonce={focusNonce}
        onMailExchange={(ex) => a.chat.injectExchange(ex.userText, ex.reply)}
      />
      <ChatPanel
        sessionId={a.sessionId}
        sessions={a.sessions}
        messages={a.messages}
        loading={a.chat.loading}
        input={a.chat.input}
        setInput={a.chat.setInput}
        pendingFile={a.chat.pendingFile}
        setPendingFile={a.chat.setPendingFile}
        onSubmit={(e) => void a.chat.submit(e)}
        onOpenMailWorkspace={openMailWorkspace}
        onSelectSession={a.selectSession}
        onNewChat={() => void a.onNewChat()}
        onDeleteSession={(id, e) => void a.actions.removeSession(id, e)}
      />
    </div>
  );
}
