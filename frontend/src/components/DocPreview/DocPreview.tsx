import type { DocumentDetail } from "../../api/documents";
import { isImage, isPdf, isTextLike } from "../../utils/docKind";
import "./DocPreview.css";

type Props = { doc: DocumentDetail; fileSrc: string };

export function DocPreview({ doc, fileSrc }: Props) {
  if (isPdf(doc)) {
    return (
      <object className="doc-frame" data={fileSrc} type="application/pdf">
        <iframe className="doc-frame" title={doc.title} src={fileSrc} />
        <p className="doc-fallback">
          <a href={fileSrc} target="_blank" rel="noreferrer">
            Ouvrir le PDF
          </a>
        </p>
      </object>
    );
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
}
