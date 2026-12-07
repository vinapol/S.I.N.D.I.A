import { ChatView } from "./components/ChatView/ChatView";
import { DocsView } from "./components/DocsView/DocsView";
import { MemoryView } from "./components/MemoryView/MemoryView";
import { SelfImprovePanel } from "./components/SelfImprovePanel/SelfImprovePanel";
import type { useAppController } from "./hooks/useAppController";

type Ctrl = ReturnType<typeof useAppController>;

export function AppMain({ a }: { a: Ctrl }) {
  if (a.tab === "docs") {
    return (
      <DocsView
        documents={a.documents}
        previewDoc={a.docs.previewDoc}
        docError={a.docs.docError}
        docBusy={a.docs.docBusy}
        onImport={(f) => void a.docs.importFile(f)}
        onOpen={(d) => void a.docs.openDoc(d)}
        onDelete={() =>
          a.docs.previewDoc && void a.actions.removeDoc(a.docs.previewDoc.id)
        }
        onClose={a.docs.closePreview}
      />
    );
  }
  if (a.tab === "relations") return <MemoryView mem={a.mem} mode="relations" />;
  if (a.tab === "self") {
    return (
      <div style={{ padding: "1rem 1.25rem", overflow: "auto", height: "100%" }}>
        <SelfImprovePanel />
      </div>
    );
  }
  return (
    <ChatView
      sessionId={a.sessionId}
      messages={a.messages}
      loading={a.chat.loading}
      input={a.chat.input}
      setInput={a.chat.setInput}
      pendingFile={a.chat.pendingFile}
      setPendingFile={a.chat.setPendingFile}
      onSubmit={(e) => void a.chat.submit(e)}
    />
  );
}
