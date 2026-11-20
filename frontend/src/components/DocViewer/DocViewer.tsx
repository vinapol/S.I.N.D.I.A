import type { DocumentDetail } from "../../api/documents";
import { documentFileUrl } from "../../api/documents";
import { DocPreview } from "../DocPreview/DocPreview";
import { DocViewerBar } from "../DocViewerBar/DocViewerBar";
import "./DocViewer.css";

type Props = {
  doc: DocumentDetail;
  onDelete: () => void;
  onClose: () => void;
};

export function DocViewer({ doc, onDelete, onClose }: Props) {
  const fileSrc = doc.file_url || documentFileUrl(doc.id);
  return (
    <section className="doc-viewer" aria-label="Document original">
      <DocViewerBar
        doc={doc}
        fileSrc={fileSrc}
        onDelete={onDelete}
        onClose={onClose}
      />
      <DocPreview doc={doc} fileSrc={fileSrc} />
    </section>
  );
}
