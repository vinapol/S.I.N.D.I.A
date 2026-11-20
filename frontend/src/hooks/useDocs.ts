import { useState } from "react";
import type { DocumentDetail, DocumentSummary } from "../api/index";
import { importDocument, loadDocument } from "./docsActions";

export function useDocs(onRefresh?: () => Promise<void>) {
  const [previewDoc, setPreviewDoc] = useState<DocumentDetail | null>(null);
  const [docError, setDocError] = useState<string | null>(null);
  const [docBusy, setDocBusy] = useState(false);

  async function openDoc(doc: DocumentSummary) {
    if (docBusy) return;
    setDocBusy(true);
    setDocError(null);
    const r = await loadDocument(doc);
    setPreviewDoc(r.doc ?? null);
    setDocError(r.error ?? null);
    setDocBusy(false);
  }

  async function importFile(file: File | null) {
    if (!file || docBusy) return;
    setDocBusy(true);
    setDocError(null);
    const up = await importDocument(file);
    if (up.error || !up.summary) {
      setDocError(up.error || "Échec upload");
      setDocBusy(false);
      return;
    }
    await onRefresh?.();
    await openDoc(up.summary);
  }

  function closePreview() {
    setPreviewDoc(null);
    setDocError(null);
  }

  return {
    previewDoc,
    setPreviewDoc,
    docError,
    docBusy,
    openDoc,
    importFile,
    closePreview,
  };
}
