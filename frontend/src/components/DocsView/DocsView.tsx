import type { DocumentDetail, DocumentSummary } from "../../api/documents";
import { DocsEmpty } from "../DocsEmpty/DocsEmpty";
import { DocsHeader } from "../DocsHeader/DocsHeader";
import { DocViewer } from "../DocViewer/DocViewer";
import "./DocsView.css";

type Props = {
  documents: DocumentSummary[];
  previewDoc: DocumentDetail | null;
  docError: string | null;
  docBusy: boolean;
  onImport: (file: File | null) => void;
  onOpen: (doc: DocumentSummary) => void;
  onDelete: () => void;
  onClose: () => void;
};

export function DocsView(p: Props) {
  return (
    <div className="shell shell-docs">
      <DocsHeader busy={p.docBusy} onImport={p.onImport} />
      <div className="doc-main">
        {p.docError ? <p className="docs-error">{p.docError}</p> : null}
        {p.previewDoc ? (
          <DocViewer
            doc={p.previewDoc}
            onDelete={p.onDelete}
            onClose={p.onClose}
          />
        ) : (
          <DocsEmpty
            documents={p.documents}
            loading={p.docBusy}
            onOpen={p.onOpen}
          />
        )}
      </div>
    </div>
  );
}
