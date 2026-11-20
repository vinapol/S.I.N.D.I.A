import {
  documentFileUrl,
  getDocument,
  uploadDocument,
  type DocumentDetail,
  type DocumentSummary,
} from "../api/index";

export async function loadDocument(doc: DocumentSummary): Promise<{
  doc?: DocumentDetail;
  error?: string;
}> {
  try {
    const res = await getDocument(doc.id);
    if (!res.ok || !res.data) {
      return { error: res.error || "Lecture impossible" };
    }
    return { doc: { ...res.data, file_url: documentFileUrl(doc.id) } };
  } catch (err) {
    return { error: err instanceof Error ? err.message : String(err) };
  }
}

export async function importDocument(file: File): Promise<{
  summary?: DocumentSummary;
  error?: string;
}> {
  try {
    const up = await uploadDocument(file);
    if (!up.ok || !up.data?.id) {
      return { error: up.error || "Échec upload" };
    }
    return {
      summary: {
        id: up.data.id,
        title: up.data.title || file.name,
        filename: up.data.filename || file.name,
      },
    };
  } catch (err) {
    return { error: err instanceof Error ? err.message : String(err) };
  }
}
