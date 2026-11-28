import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { listInvoices } from "../api/invoices";
import type { useAppController } from "../hooks/useAppController";
import {
  extractArtifactsFromMessages,
  isInvoiceLang,
  parseInvoiceFence,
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
  /** Ids masqués (persistés) — les artefacts chat sont recalculés à chaque message. */
  hidden: string[];
};

const BASE_KEY = "__base__";
const ART_STORE_KEY = "sindia.workspace.artifacts.v1";

function loadArtByScope(): Record<string, ArtBucket> {
  try {
    const raw = sessionStorage.getItem(ART_STORE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Record<
      string,
      { inbox?: WorkspaceArtifact[]; hidden?: string[] }
    >;
    const out: Record<string, ArtBucket> = {};
    for (const [k, v] of Object.entries(parsed || {})) {
      out[k] = {
        inbox: Array.isArray(v?.inbox) ? v.inbox : [],
        hidden: Array.isArray(v?.hidden) ? v.hidden.map(String) : [],
      };
    }
    return out;
  } catch {
    return {};
  }
}

function saveArtByScope(state: Record<string, ArtBucket>) {
  try {
    sessionStorage.setItem(ART_STORE_KEY, JSON.stringify(state));
  } catch {
    /* quota / private mode */
  }
}

export function SindiaApp({
  a,
  onLogout,
}: {
  a: Ctrl;
  onLogout?: () => void;
}) {
  const [artByScope, setArtByScope] = useState<Record<string, ArtBucket>>(loadArtByScope);
  const [focusArtId, setFocusArtId] = useState<string | null>(null);
  const [focusNonce, setFocusNonce] = useState(0);
  const [focusSuiviTriNonce, setFocusSuiviTriNonce] = useState(0);
  const [codePageOpen, setCodePageOpen] = useState(false);
  const [partsPageOpen, setPartsPageOpen] = useState(false);
  /** null = pas encore chargé ; Set des n° encore au registre. */
  const [liveInvoiceNums, setLiveInvoiceNums] = useState<Set<string> | null>(
    null,
  );
  const prevMsgLen = useRef(a.messages.length);

  const scopeKey = a.projects.activeId || BASE_KEY;
  const bucket = artByScope[scopeKey] || {
    inbox: [] as WorkspaceArtifact[],
    hidden: [] as string[],
  };
  const hiddenSet = useMemo(() => new Set(bucket.hidden), [bucket.hidden]);

  function invoiceRef(art: WorkspaceArtifact): string | null {
    const fence = parseInvoiceFence(art.body);
    const fromFence =
      art.body.match(/^number\s*:\s*(\S+)/im)?.[1]?.trim() ||
      fence.title?.match(/\b(FAC-\d{6}-[A-Za-z0-9]+)\b/i)?.[1] ||
      art.title.match(/\b(FAC-\d{6}-[A-Za-z0-9]+)\b/i)?.[1] ||
      art.body.match(/\b(FAC-\d{6}-[A-Za-z0-9]+)\b/i)?.[1];
    return fromFence ? fromFence.toUpperCase() : null;
  }

  function isLiveInvoice(art: WorkspaceArtifact): boolean {
    if (!isInvoiceLang(art.lang)) return true;
    // En attendant le registre : ne pas afficher d'anciennes factures fantômes
    if (liveInvoiceNums === null) return false;
    const num = invoiceRef(art);
    if (!num) return false;
    return liveInvoiceNums.has(num);
  }

  const artifacts = useMemo(() => {
    const fromChat = extractArtifactsFromMessages(a.messages);
    const chatIds = new Set(fromChat.map((x) => x.id));
    return [
      ...bucket.inbox.filter((x) => !chatIds.has(x.id) && !hiddenSet.has(x.id)),
      ...fromChat.filter((x) => !hiddenSet.has(x.id)),
    ].filter(isLiveInvoice);
    // isLiveInvoice depends on liveInvoiceNums
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a.messages, bucket.inbox, hiddenSet, liveInvoiceNums]);

  // Sync registre factures → masque les artefacts chat orphelins (après purge)
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const res = await listInvoices();
        if (cancelled) return;
        const nums = new Set(
          (res.data || [])
            .map((x) => String(x.invoice_number || "").toUpperCase())
            .filter(Boolean),
        );
        setLiveInvoiceNums(nums);

        const orphans = extractArtifactsFromMessages(a.messages).filter(
          (art) => {
            if (!isInvoiceLang(art.lang)) return false;
            const num = invoiceRef(art);
            return !num || !nums.has(num);
          },
        );
        if (orphans.length === 0) return;
        const orphanIds = orphans.map((o) => o.id);
        patchScope((b) => ({
          ...b,
          hidden: [...new Set([...b.hidden, ...orphanIds])],
          inbox: b.inbox.filter((x) => !orphanIds.includes(x.id)),
        }));
        if (focusArtId && orphanIds.includes(focusArtId)) {
          setFocusArtId(null);
        }
      } catch {
        if (!cancelled) setLiveInvoiceNums(new Set());
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a.messages.length, a.sessionId]);

  function patchScope(mut: (b: ArtBucket) => ArtBucket) {
    setArtByScope((prev) => {
      const cur = prev[scopeKey] || {
        inbox: [] as WorkspaceArtifact[],
        hidden: [] as string[],
      };
      const next = { ...prev, [scopeKey]: mut(cur) };
      saveArtByScope(next);
      return next;
    });
  }

  function addArtifact(art: WorkspaceArtifact) {
    patchScope((b) => ({
      hidden: b.hidden.filter((x) => x !== art.id),
      inbox: [art, ...b.inbox.filter((x) => x.id !== art.id)],
    }));
  }

  function removeArtifact(id: string) {
    const art =
      artifacts.find((x) => x.id === id) ||
      bucket.inbox.find((x) => x.id === id) ||
      null;
    // Masquer aussi les autres fences même media (re-extract chat)
    const media = art?.body?.match(/^media\s*:\s*(\S+)/im)?.[1]?.trim();
    const docId = art?.body?.match(/^document_id\s*:\s*(\S+)/im)?.[1]?.trim();
    const extraIds =
      media
        ? extractArtifactsFromMessages(a.messages)
            .filter(
              (x) =>
                x.id !== id &&
                (x.body.includes(`media: ${media}`) ||
                  x.body.includes(`media:${media}`)),
            )
            .map((x) => x.id)
        : [];
    patchScope((b) => ({
      hidden: [...new Set([...b.hidden, id, ...extraIds])],
      inbox: b.inbox.filter((x) => x.id !== id && !extraIds.includes(x.id)),
    }));
    if (focusArtId === id || (focusArtId && extraIds.includes(focusArtId))) {
      setFocusArtId(null);
    }
    // Document indexé = copie séparée : le retirer aussi
    if (docId) {
      void (async () => {
        try {
          const { deleteDocument } = await import("../api/documents");
          await deleteDocument(docId);
          await a.refresh();
        } catch {
          /* ignore */
        }
      })();
    }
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
    const arts = extractArtifactsFromMessages([last]);
    const mail = arts.find((x) => x.kind === "mail");
    const inv = arts.find(
      (x) => x.lang === "invoice" || x.lang === "facture",
    );
    if (inv) {
      const num = invoiceRef(inv);
      if (num) {
        setLiveInvoiceNums((prev) => {
          const next = new Set(prev || []);
          next.add(num);
          return next;
        });
      }
      openMailWorkspace(inv.id);
      return;
    }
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
