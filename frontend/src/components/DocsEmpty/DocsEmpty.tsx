import type { DocumentSummary } from "../../api/documents";
import "./DocsEmpty.css";

type Props = {
  documents: DocumentSummary[];
  loading?: boolean;
  onOpen: (doc: DocumentSummary) => void;
};

export function DocsEmpty({ documents, loading, onOpen }: Props) {
  if (loading) return <div className="docs-empty">Chargement…</div>;
  return (
    <div className="docs-empty">
      <p className="docs-empty-title">Aucun document ouvert</p>
      <p>
        Choisis un fichier dans la bibliothèque, ou importe-en un nouveau.
      </p>
      {documents.length > 0 ? (
        <ul className="docs-quick">
          {documents.slice(0, 8).map((d) => (
            <li key={d.id}>
              <button type="button" onClick={() => onOpen(d)}>
                {d.title}
                <span>{d.filename}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
