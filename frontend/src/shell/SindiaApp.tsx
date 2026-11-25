import { useMemo, useState } from "react";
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
        onMailExchange={(ex) => a.chat.injectExchange(ex.userText, ex.reply)}
        onSelectSession={a.selectSession}
        onNewChat={() => void a.onNewChat()}
        onDeleteSession={(id, e) => void a.actions.removeSession(id, e)}
      />
    </div>
  );
}
