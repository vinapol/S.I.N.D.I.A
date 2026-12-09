import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { listInvoices } from "../api/invoices";
import { patchSessionArtifact, stripSessionArtifact } from "../api/sessions";
import type { useAppController } from "../hooks/useAppController";
import { useIsMobileShell } from "../hooks/useMediaQuery";
import {
  artifactContentKey,
  extractArtifactsFromMessages,
  isInvoiceLang,
  parseInvoiceFence,
  replaceFenceInText,
  stripFenceFromText,
  type WorkspaceArtifact,
} from "../utils/fences";
import { ChatPanel } from "./ChatPanel";
import { WorkspacePanel } from "./WorkspacePanel";

type MobilePane = "chat" | "workspace";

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

function readArtStore(storage: Storage): Record<string, ArtBucket> | null {
  try {
    const raw = storage.getItem(ART_STORE_KEY);
    if (!raw) return null;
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
    return null;
  }
}

function loadArtByScope(): Record<string, ArtBucket> {
  // localStorage survit au refresh / nouvel onglet ; migrer depuis sessionStorage
  const fromLocal = readArtStore(localStorage);
  if (fromLocal) return fromLocal;
  const fromSession = readArtStore(sessionStorage);
  if (fromSession) {
    try {
      localStorage.setItem(ART_STORE_KEY, JSON.stringify(fromSession));
      sessionStorage.removeItem(ART_STORE_KEY);
    } catch {
      /* ignore */
    }
    return fromSession;
  }
  return {};
}

function saveArtByScope(state: Record<string, ArtBucket>) {
  try {
    localStorage.setItem(ART_STORE_KEY, JSON.stringify(state));
  } catch {
    try {
      sessionStorage.setItem(ART_STORE_KEY, JSON.stringify(state));
    } catch {
      /* quota / private mode */
    }
  }
}

function isArtifactHidden(art: WorkspaceArtifact, hidden: Set<string>): boolean {
  if (hidden.has(art.id)) return true;
  const ck = artifactContentKey(art.lang, art.body);
  return hidden.has(ck);
}

export function SindiaApp({
  a,
  onLogout,
}: {
  a: Ctrl;
  onLogout?: () => void;
}) {
  const isMobile = useIsMobileShell();
  const [mobilePane, setMobilePane] = useState<MobilePane>("chat");
  const [artByScope, setArtByScope] = useState<Record<string, ArtBucket>>(loadArtByScope);
  const [focusArtId, setFocusArtId] = useState<string | null>(null);
  const [focusNonce, setFocusNonce] = useState(0);
  const [focusSuiviTriNonce, setFocusSuiviTriNonce] = useState(0);
  const [focusSuiviPlansNonce, setFocusSuiviPlansNonce] = useState(0);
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
      ...bucket.inbox.filter(
        (x) => !chatIds.has(x.id) && !isArtifactHidden(x, hiddenSet),
      ),
      ...fromChat.filter((x) => !isArtifactHidden(x, hiddenSet)),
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

  // Ancien export tableur (réponse sans fence) → Artefacts dès qu'un doc .md existe
  useEffect(() => {
    const hasMdArt = artifacts.some(
      (x) => x.lang === "md" || x.lang === "markdown" || x.kind === "document",
    );
    if (hasMdArt) return;
    const exportMsg = [...a.messages]
      .reverse()
      .find(
        (m) =>
          m.role === "assistant" &&
          /ligne\(s\)\s+exportée/i.test(m.text || "") &&
          !/```md/i.test(m.text || ""),
      );
    if (!exportMsg) return;
    const doc = a.documents.find((d) =>
      /extrait|tableur|\.md$/i.test(
        `${d.title || ""} ${d.filename || ""}`,
      ),
    );
    if (!doc) return;
    let cancelled = false;
    void (async () => {
      try {
        const { getDocument } = await import("../api/documents");
        const res = await getDocument(doc.id);
        const body = (res.data?.text || "").trim();
        if (cancelled || !body) return;
        const art: WorkspaceArtifact = {
          id: `doc:${doc.id}`,
          msgId: exportMsg.id,
          kind: "document",
          lang: "md",
          title: doc.title || doc.filename || "extrait",
          body,
          short: "MD",
          source: "chat",
        };
        addArtifact(art);
        setFocusArtId(art.id);
        setFocusNonce((n) => n + 1);
      } catch {
        /* ignore */
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a.messages.length, a.documents.length, artifacts.length]);

  async function saveArtifact(
    art: WorkspaceArtifact,
    nextBody: string,
  ): Promise<boolean> {
    const lang = art.lang || "text";
    const oldBody = art.body;
    const newBody = nextBody;
    if (oldBody === newBody) return true;

    a.setMessages((msgs) =>
      msgs.map((m) => {
        if (m.role !== "assistant") return m;
        const next = replaceFenceInText(m.text, lang, oldBody, newBody);
        return next.replaced ? { ...m, text: next.text } : m;
      }),
    );

    const oldKey = artifactContentKey(lang, oldBody);
    const newKey = artifactContentKey(lang, newBody);
    patchScope((b) => ({
      ...b,
      inbox: b.inbox.map((x) => {
        if (x.id === art.id) return { ...x, body: newBody };
        if (artifactContentKey(x.lang, x.body) === oldKey) {
          return { ...x, body: newBody, id: newKey };
        }
        return x;
      }),
      hidden: b.hidden.map((h) => (h === oldKey ? newKey : h)),
    }));

    try {
      const res = await patchSessionArtifact(a.sessionId, {
        lang,
        old_body: oldBody,
        new_body: newBody,
      });
      return Boolean(res.ok);
    } catch {
      return false;
    }
  }

  function removeArtifact(id: string) {
    const art =
      artifacts.find((x) => x.id === id) ||
      bucket.inbox.find((x) => x.id === id) ||
      null;
    const media = art?.body?.match(/^media\s*:\s*(\S+)/im)?.[1]?.trim();
    const docId = art?.body?.match(/^document_id\s*:\s*(\S+)/im)?.[1]?.trim();
    const contentKey = art
      ? artifactContentKey(art.lang, art.body)
      : null;
    const isMail = art?.kind === "mail" || art?.lang === "mail";

    // 1) Retirer de l'inbox locale
    patchScope((b) => ({
      ...b,
      inbox: b.inbox.filter((x) => {
        if (x.id === id) return false;
        if (contentKey && artifactContentKey(x.lang, x.body) === contentKey) {
          return false;
        }
        if (
          media &&
          (x.body.includes(`media: ${media}`) || x.body.includes(`media:${media}`))
        ) {
          return false;
        }
        return true;
      }),
      // Plus de soft-hide pour les suppressions chat : on strip l'historique.
      // On garde hidden seulement pour alertes / cas sans body.
      hidden: art?.source?.startsWith("alert")
        ? [...new Set([...b.hidden, id, ...(contentKey ? [contentKey] : [])])]
        : b.hidden.filter((h) => h !== id && h !== contentKey),
    }));
    if (focusArtId === id) setFocusArtId(null);

    // 2) Strip réel du fence dans les messages + session backend
    if (art && art.source !== "alert-mail" && art.source !== "alert-slack") {
      const lang = art.lang || "text";
      const body = art.body;
      a.setMessages((msgs) =>
        msgs
          .map((m) => {
            if (m.role !== "assistant") return m;
            const next = stripFenceFromText(m.text, lang, body);
            return next.removed ? { ...m, text: next.text } : m;
          })
          .filter((m) => m.role === "user" || m.text.trim().length > 0),
      );
      void stripSessionArtifact(a.sessionId, {
        lang,
        body,
        clear_mail_draft: isMail,
      }).catch(() => {
        /* offline : déjà retiré localement */
      });
    }

    // 3) Mémoriser la suppression pour SINDIA (sauf si deleteDocument le fera)
    if (art && !docId) {
      const kindLabel =
        art.kind === "mail"
          ? "brouillon mail"
          : art.kind === "code"
            ? "fichier code"
            : art.kind === "document"
              ? "document"
              : "fichier";
      const title = (art.title || "sans titre").trim();
      void (async () => {
        try {
          const [{ createFact }, { fetchMe }, { DEFAULT_USER_ID }] =
            await Promise.all([
              import("../api/memory"),
              import("../api/auth"),
              import("../lib/identity"),
            ]);
          let who = DEFAULT_USER_ID;
          try {
            const me = await fetchMe();
            who = (me.display_name || me.user_id || DEFAULT_USER_ID).trim();
          } catch {
            /* auth off */
          }
          const now = new Date();
          const date = now.toLocaleDateString("fr-FR");
          const time = now.toLocaleTimeString("fr-FR", {
            hour: "2-digit",
            minute: "2-digit",
          });
          await createFact(
            `Le ${date} à ${time}, ${who} a supprimé le ${kindLabel} « ${title} » du Workspace. Ne plus le proposer comme disponible.`,
            [
              "workspace",
              "suppression",
              art.kind,
              who.toLowerCase().slice(0, 48),
              title.toLowerCase().slice(0, 48),
            ],
          );
          await a.mem.refresh();
        } catch {
          /* ignore */
        }
      })();
    }

    if (docId) {
      void (async () => {
        try {
          const { deleteDocument } = await import("../api/documents");
          await deleteDocument(docId);
          await a.refresh();
          await a.mem.refresh();
        } catch {
          /* ignore */
        }
      })();
    }
  }

  function askSindia(prompt: string) {
    a.chat.setInput(prompt);
    if (isMobile) setMobilePane("chat");
  }

  function discussDoc(doc: {
    id: string;
    title?: string;
    filename: string;
    body?: string;
  }) {
    const apply = (body?: string) => {
      a.chat.discussDoc({
        id: doc.id,
        title: doc.title,
        filename: doc.filename || doc.title || "document",
        body,
      });
      if (!a.chat.input.trim()) {
        a.chat.setInput(
          "Extrais les relations de ce document ; cherche sur le web si utile, puis résume.",
        );
      }
      if (isMobile) setMobilePane("chat");
    };
    if (doc.body) {
      apply(doc.body);
      return;
    }
    // Précharge le texte (complète le joint serveur)
    void (async () => {
      try {
        const { getDocument } = await import("../api/documents");
        const res = await getDocument(doc.id);
        apply((res.data?.text || "").trim() || undefined);
      } catch {
        apply(undefined);
      }
    })();
  }

  function discussArtifact(art: {
    id: string;
    title: string;
    body: string;
  }) {
    const fromDocPrefix = /^doc:(.+)$/i.exec(art.id)?.[1]?.trim();
    const hit =
      (fromDocPrefix &&
        a.documents.find((d) => d.id === fromDocPrefix)) ||
      a.documents.find(
        (d) =>
          d.id === art.id ||
          (!!d.title && d.title === art.title) ||
          (!!d.filename &&
            (d.filename === art.title ||
              art.title.includes(d.filename) ||
              d.filename.includes(art.title))),
      );
    if (hit) {
      discussDoc({
        id: hit.id,
        title: hit.title || art.title,
        filename: hit.filename || art.title,
        body: art.body || undefined,
      });
      return;
    }
    discussDoc({
      id: `artifact:${art.id}`,
      title: art.title,
      filename: art.title || "artefact",
      body: art.body,
    });
  }

  function openMailWorkspace(artifactId: string) {
    setFocusArtId(artifactId);
    setFocusNonce((n) => n + 1);
    if (isMobile) setMobilePane("workspace");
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
      if (isMobile) setMobilePane("workspace");
      return;
    }
    const arts = extractArtifactsFromMessages([last]);
    const mail = arts.find((x) => x.kind === "mail");
    const inv = arts.find(
      (x) => x.lang === "invoice" || x.lang === "facture",
    );
    const sheetDoc = arts.find(
      (x) =>
        x.kind === "document" ||
        x.lang === "md" ||
        x.lang === "markdown",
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
    if (mail) {
      openMailWorkspace(mail.id);
      return;
    }
    // Export tableur / .md → Artefacts workspace
    if (sheetDoc) openMailWorkspace(sheetDoc.id);
  }, [a.messages, a.chat.loading, isMobile]);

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

  const appClass = [
    "app",
    isMobile ? "app--mobile" : "",
    isMobile ? `app--mobile-${mobilePane}` : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={appClass} id="app">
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
        onSaveArtifact={saveArtifact}
        onRemoveDoc={(id) => a.actions.removeDoc(id)}
        onAskSindia={askSindia}
        onDiscussDoc={discussDoc}
        onDiscussArtifact={discussArtifact}
        focusArtifactId={focusArtId}
        focusNonce={focusNonce}
        focusSuiviTriNonce={focusSuiviTriNonce}
        focusSuiviPlansNonce={focusSuiviPlansNonce}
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
        pendingDoc={a.chat.pendingDoc}
        setPendingDoc={a.chat.setPendingDoc}
        tokenToday={a.tokenToday}
        tokenLast={a.tokenLast}
        onSubmit={(e) => void a.chat.submit(e)}
        onSendText={(text) => void a.chat.sendText(text)}
        onVoiceCommand={(text) => void a.chat.sendText(text)}
        onOpenMailWorkspace={openMailWorkspace}
        onDocumentsChanged={() => void a.refresh()}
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
        onOpenPlansPanel={() => {
          setFocusSuiviPlansNonce((n) => n + 1);
          if (isMobile) setMobilePane("workspace");
        }}
      />
      {isMobile ? (
        <nav className="mobile-tabbar" aria-label="Navigation mobile">
          <button
            type="button"
            className={`mobile-tab od-touch${mobilePane === "chat" ? " is-active" : ""}`}
            aria-current={mobilePane === "chat" ? "page" : undefined}
            onClick={() => setMobilePane("chat")}
          >
            Chat
          </button>
          <button
            type="button"
            className={`mobile-tab od-touch${mobilePane === "workspace" ? " is-active" : ""}`}
            aria-current={mobilePane === "workspace" ? "page" : undefined}
            onClick={() => setMobilePane("workspace")}
          >
            Espace
          </button>
        </nav>
      ) : null}
    </div>
  );
}
