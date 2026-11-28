import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import type { useAppController } from "../hooks/useAppController";
import {
  extractArtifactsFromMessages,
  type WorkspaceArtifact,
} from "../utils/fences";
import { ChatPanel } from "./ChatPanel";
import { WorkspacePanel } from "./WorkspacePanel";

const CodeEditorPage = lazy(() =>
  import("./CodeEditorPage").then((m) => ({ default: m.CodeEditorPage })),
);
const Parts3DPage = lazy(() =>
  import("./Parts3DPage").then((m) => ({ default: m.Parts3DPage })),
);

type Ctrl = ReturnType<typeof useAppController>;

type ArtBucket = {
  inbox: WorkspaceArtifact[];
  hidden: Set<string>;
};

const BASE_KEY = "__base__";

export function SindiaApp({
  a,
  onLogout,
}: {
  a: Ctrl;
  onLogout?: () => void;
}) {
  const [artByScope, setArtByScope] = useState<Record<string, ArtBucket>>({});
  const [focusArtId, setFocusArtId] = useState<string | null>(null);
  const [focusNonce, setFocusNonce] = useState(0);
  const [focusSuiviTriNonce, setFocusSuiviTriNonce] = useState(0);
  const [codePageOpen, setCodePageOpen] = useState(false);
  const [partsPageOpen, setPartsPageOpen] = useState(false);
  const prevMsgLen = useRef(a.messages.length);

  const scopeKey = a.projects.activeId || BASE_KEY;
  const bucket = artByScope[scopeKey] || {
    inbox: [],
    hidden: new Set<string>(),
  };

  const artifacts = useMemo(() => {
    const fromChat = extractArtifactsFromMessages(a.messages);
    const chatIds = new Set(fromChat.map((x) => x.id));
    return [
      ...bucket.inbox.filter((x) => !chatIds.has(x.id)),
      ...fromChat,
    ].filter((x) => !bucket.hidden.has(x.id));
  }, [a.messages, bucket]);

  function patchScope(mut: (b: ArtBucket) => ArtBucket) {
    setArtByScope((prev) => {
      const cur = prev[scopeKey] || {
        inbox: [] as WorkspaceArtifact[],
        hidden: new Set<string>(),
      };
      return { ...prev, [scopeKey]: mut(cur) };
    });
  }

  function addArtifact(art: WorkspaceArtifact) {
    patchScope((b) => {
      const hidden = new Set(b.hidden);
      hidden.delete(art.id);
      return {
        hidden,
        inbox: [art, ...b.inbox.filter((x) => x.id !== art.id)],
      };
    });
  }

  function removeArtifact(id: string) {
    patchScope((b) => {
      const hidden = new Set(b.hidden);
      hidden.add(id);
      return {
        hidden,
        inbox: b.inbox.filter((x) => x.id !== id),
      };
    });
    if (focusArtId === id) setFocusArtId(null);
  }

  function askSindia(prompt: string) {
    a.chat.setInput(prompt);
  }

  function openMailWorkspace(artifactId: string) {
    setFocusArtId(artifactId);
    setFocusNonce((n) => n + 1);
  }

  // Reset focus artefact quand on change de projet
  useEffect(() => {
    setFocusArtId(null);
    prevMsgLen.current = a.messages.length;
  }, [a.projects.activeId]);

  // Nouveau brouillon ```mail → Workspace ; triage → Suivi / Tri mail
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
    const text = (last.text || "").trim();
    if (
      /^Triage proposé\b/i.test(text) ||
      /^Un triage est déjà en attente/i.test(text)
    ) {
      setFocusSuiviTriNonce((n) => n + 1);
      return;
    }
    const mail = extractArtifactsFromMessages([last]).find(
      (x) => x.kind === "mail",
    );
    if (mail) openMailWorkspace(mail.id);
  }, [a.messages, a.chat.loading]);

  const scopeLabel = a.projects.active
    ? `${a.projects.active.kind === "pro" ? "Pro" : "Code"} · ${a.projects.active.name}`
    : "Hors projet";

  if (codePageOpen) {
    return (
      <div className="app app-code-page" id="app">
        <Suspense
          fallback={
            <div className="code-page" role="status">
              Chargement de l’éditeur…
            </div>
          }
        >
          <CodeEditorPage
            projects={a.projects}
            onBack={() => setCodePageOpen(false)}
          />
        </Suspense>
      </div>
    );
  }

  if (partsPageOpen) {
    return (
      <div className="app app-code-page" id="app">
        <Suspense
          fallback={
            <div className="parts-page" role="status">
              Chargement de l’atelier 3D…
            </div>
          }
        >
          <Parts3DPage mem={a.mem} onBack={() => setPartsPageOpen(false)} />
        </Suspense>
      </div>
    );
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
        onRemoveArtifact={removeArtifact}
        onRemoveDoc={(id) => a.actions.removeDoc(id)}
        onAskSindia={askSindia}
        focusArtifactId={focusArtId}
        focusNonce={focusNonce}
        focusSuiviTriNonce={focusSuiviTriNonce}
        onMailExchange={(ex) => a.chat.injectExchange(ex.userText, ex.reply)}
        projects={a.projects}
        scopeLabel={scopeLabel}
        onOpenCodePage={() => setCodePageOpen(true)}
        onOpenPartsPage={() => setPartsPageOpen(true)}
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
        onVoiceCommand={(text) => void a.chat.sendText(text)}
        onOpenMailWorkspace={openMailWorkspace}
        onSelectSession={a.selectSession}
        onNewChat={() => void a.onNewChat()}
        onDeleteSession={(id, e) => void a.actions.removeSession(id, e)}
        onRenameSession={(id, title) => void a.actions.renameSession(id, title)}
        onLogout={onLogout}
        scopeLabel={scopeLabel}
        projectRoot={
          a.projects.active?.kind === "code"
            ? a.projects.active.root_path || null
            : null
        }
      />
    </div>
  );
}
