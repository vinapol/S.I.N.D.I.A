import { AppMain } from "./AppMain";
import { EdgeArrow } from "./components/EdgeArrow/EdgeArrow";
import { Layout } from "./components/Layout/Layout";
import { Sidebar } from "./components/Sidebar/Sidebar";
import { ConfirmDialog } from "./components/ConfirmDialog/ConfirmDialog";
import { useAppController } from "./hooks/useAppController";
import "./App.css";

export default function App() {
  const a = useAppController();
  return (
    <Layout sidebarOpen={a.sidebarOpen}>
      <Sidebar
        tab={a.tab}
        sessionId={a.sessionId}
        sessions={a.sessions}
        documents={a.documents}
        facts={a.mem.facts}
        subsets={a.mem.subsets}
        instances={a.mem.instances}
        setOps={a.mem.setOps}
        decls={a.mem.decls}
        pairs={a.mem.pairs}
        previewId={a.docs.previewDoc?.id}
        onCollapse={() => a.setSidebarOpen(false)}
        onNewChat={() => void a.onNewChat()}
        onChats={() => a.setTab("chats")}
        onDocs={() => a.setTab("docs")}
        onMemory={() => a.setTab("memory")}
        onRelations={() => a.setTab("relations")}
        onSelectSession={a.selectSession}
        onDeleteSession={(id, e) => void a.actions.removeSession(id, e)}
        onSelectDoc={(d) => {
          a.setTab("docs");
          void a.docs.openDoc(d);
        }}
        onDeleteDoc={(id, e) => void a.actions.removeDoc(id, e)}
      />
      {!a.sidebarOpen ? (
        <EdgeArrow onOpen={() => a.setSidebarOpen(true)} />
      ) : null}
      <AppMain a={a} />
      {a.actions.pending ? (
        <ConfirmDialog
          title={
            a.actions.pending.kind === "session"
              ? "Supprimer cette conversation ?"
              : "Supprimer ce document ?"
          }
          message="Cette action est définitive."
          confirmLabel="Supprimer"
          onConfirm={() => void a.actions.confirmPending()}
          onCancel={a.actions.cancelPending}
        />
      ) : null}
    </Layout>
  );
}
