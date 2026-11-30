import { useState, type MouseEvent } from "react";
import { deleteDocument, deleteSession, patchSession } from "../api/index";
import type { DocumentDetail } from "../api/documents";
import { newSessionId } from "../session";

type Opts = {
  sessionId: string;
  adopt: (id: string) => void;
  setMessages: (msgs: []) => void;
  previewDoc: DocumentDetail | null;
  setPreviewDoc: (d: DocumentDetail | null) => void;
  closePreview: () => void;
  refresh: () => Promise<void>;
  refreshMemory?: () => Promise<void>;
};

export type PendingDelete = { kind: "session" | "doc"; id: string };

export function useAppActions(o: Opts) {
  const [pending, setPending] = useState<PendingDelete | null>(null);

  function removeSession(id: string, e: MouseEvent) {
    e.stopPropagation();
    setPending({ kind: "session", id });
  }

  function removeDoc(id: string, e?: MouseEvent) {
    e?.stopPropagation();
    setPending({ kind: "doc", id });
  }

  async function renameSession(id: string, title: string) {
    try {
      const res = await patchSession(id, { title });
      if (!res.ok) throw new Error(res.error || "renommage impossible");
      await o.refresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err));
    }
  }

  async function confirmPending() {
    const p = pending;
    if (!p) return;
    setPending(null);
    try {
      if (p.kind === "session") {
        await deleteSession(p.id);
        if (p.id === o.sessionId) {
          o.adopt(newSessionId());
          o.setMessages([]);
        }
        await o.refresh();
      } else {
        // deleteDocument côté API crée aussi un fait mémoire « suppression »
        await deleteDocument(p.id);
        if (o.previewDoc?.id === p.id) o.closePreview();
        await o.refresh();
        await o.refreshMemory?.();
      }
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err));
    }
  }

  function cancelPending() {
    setPending(null);
  }

  return {
    removeSession,
    removeDoc,
    renameSession,
    pending,
    confirmPending,
    cancelPending,
  };
}
