import type { MouseEvent } from "react";
import { createSession, deleteDocument, deleteSession } from "../api/index";
import type { DocumentDetail } from "../api/documents";

type Opts = {
  sessionId: string;
  adopt: (id: string) => void;
  setMessages: (msgs: []) => void;
  previewDoc: DocumentDetail | null;
  setPreviewDoc: (d: DocumentDetail | null) => void;
  closePreview: () => void;
  refresh: () => Promise<void>;
};

export function useAppActions(o: Opts) {
  async function removeSession(id: string, e: MouseEvent) {
    e.stopPropagation();
    if (!confirm("Supprimer cette conversation ?")) return;
    try {
      await deleteSession(id);
      if (id === o.sessionId) {
        const res = await createSession();
        if (res.ok && res.data?.id) {
          o.adopt(res.data.id);
          o.setMessages([]);
        }
      }
      await o.refresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err));
    }
  }

  async function removeDoc(id: string, e?: MouseEvent) {
    e?.stopPropagation();
    if (!confirm("Supprimer ce document ?")) return;
    try {
      await deleteDocument(id);
      if (o.previewDoc?.id === id) o.closePreview();
      await o.refresh();
    } catch (err) {
      alert(err instanceof Error ? err.message : String(err));
    }
  }

  return { removeSession, removeDoc };
}
