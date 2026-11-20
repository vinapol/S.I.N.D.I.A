import type { DocumentDetail } from "../../api/documents";
import { formatBytes } from "../../utils/format";
import { GhostButton } from "../GhostButton/GhostButton";
import "./DocViewerBar.css";

type Props = {
  doc: DocumentDetail;
  fileSrc: string;
  onDelete: () => void;
  onClose: () => void;
};

export function DocViewerBar({ doc, fileSrc, onDelete, onClose }: Props) {
  return (
    <div className="doc-viewer-bar">
      <div className="doc-viewer-meta">
        <strong>{doc.title}</strong>
        <span>
          {doc.filename}
          {doc.byte_size != null ? ` · ${formatBytes(doc.byte_size)}` : ""}
          {doc.mime_type ? ` · ${doc.mime_type}` : ""}
        </span>
      </div>
      <div className="doc-viewer-actions">
        <a
          className="ghost-btn doc-open"
          href={fileSrc}
          target="_blank"
          rel="noreferrer"
        >
          Ouvrir
        </a>
        <GhostButton danger onClick={onDelete}>
          Supprimer
        </GhostButton>
        <GhostButton onClick={onClose}>Fermer</GhostButton>
      </div>
    </div>
  );
}
