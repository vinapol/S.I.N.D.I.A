import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import type { DocumentDetail } from "../../api/documents";
import { DocPreview } from "./DocPreview";
import "./DocModal.css";

type Props = {
  doc: DocumentDetail;
  fileSrc: string;
  onClose: () => void;
};

export function DocModal({ doc, fileSrc, onClose }: Props) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose]);

  const title = doc.title || doc.filename || "Document";

  return createPortal(
    <div className="doc-modal-root" role="presentation">
      <button
        type="button"
        className="doc-modal-scrim"
        aria-label="Fermer"
        onClick={onClose}
      />
      <div
        className="doc-modal-panel"
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <header className="doc-modal-head">
          <div className="doc-modal-titles">
            <strong className="od-truncate">{title}</strong>
            {doc.filename && doc.filename !== title ? (
              <span className="od-truncate">{doc.filename}</span>
            ) : null}
          </div>
          <div className="doc-modal-actions">
            <a
              href={fileSrc}
              target="_blank"
              rel="noreferrer"
              className="doc-modal-link"
            >
              Onglet
            </a>
            <button
              ref={closeRef}
              type="button"
              className="doc-modal-close"
              onClick={onClose}
            >
              Fermer
            </button>
          </div>
        </header>
        <div className="doc-modal-body no-scrollbar">
          <DocPreview doc={doc} fileSrc={fileSrc} large />
        </div>
      </div>
    </div>,
    document.body,
  );
}
