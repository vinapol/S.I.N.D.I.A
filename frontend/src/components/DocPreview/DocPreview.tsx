import type { KeyboardEvent, MouseEvent } from "react";
import type { DocumentDetail } from "../../api/documents";
import { isImage, isPdf, isTextLike } from "../../utils/docKind";
import { PdfCanvas } from "./PdfCanvas";
import "./DocPreview.css";

type Props = {
  doc: DocumentDetail;
  fileSrc: string;
  /** Mode grand (modal) */
  large?: boolean;
  /** Clic sur l’aperçu → agrandir */
  onExpand?: () => void;
};

export function DocPreview({ doc, fileSrc, large = false, onExpand }: Props) {
  const body = (() => {
    if (isPdf(doc)) {
      return <PdfCanvas fileSrc={fileSrc} title={doc.title || doc.filename} />;
    }
    if (isImage(doc)) {
      return (
        <div className="doc-image-wrap">
          <img src={fileSrc} alt={doc.title} />
        </div>
      );
    }
    if (isTextLike(doc)) {
      return <pre className="doc-text">{doc.text || "(vide)"}</pre>;
    }
    return (
      <div className="doc-fallback">
        <p>Aperçu natif non disponible pour ce type.</p>
        <a href={fileSrc} target="_blank" rel="noreferrer">
          Télécharger / ouvrir le fichier original
        </a>
        {doc.text ? (
          <pre className="doc-text">{doc.text.slice(0, 4000)}</pre>
        ) : null}
      </div>
    );
  })();

  if (large || !onExpand) {
    return (
      <div className={`doc-preview-root${large ? " is-large" : ""}`}>{body}</div>
    );
  }

  function handleClick(e: MouseEvent<HTMLDivElement>) {
    const t = e.target as HTMLElement;
    if (t.closest("a, button, input, textarea")) return;
    onExpand?.();
  }

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onExpand?.();
    }
  }

  return (
    <div
      className="doc-preview-root doc-preview-hit"
      role="button"
      tabIndex={0}
      title="Afficher en grand"
      aria-label="Afficher le document en grand"
      onClick={handleClick}
      onKeyDown={onKey}
    >
      {body}
      <span className="doc-preview-hint">Cliquer pour agrandir</span>
    </div>
  );
}
