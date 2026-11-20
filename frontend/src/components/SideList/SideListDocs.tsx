import type { MouseEvent } from "react";
import type { DocumentSummary } from "../../api/documents";
import { SideRow } from "../SideRow/SideRow";

type Props = {
  documents: DocumentSummary[];
  previewId?: string | null;
  onSelectDoc: (doc: DocumentSummary) => void;
  onDeleteDoc: (id: string, e: MouseEvent) => void;
};

export function SideListDocs(p: Props) {
  if (!p.documents.length) {
    return <p className="side-empty">Aucun document uploadé.</p>;
  }
  return (
    <div className="side-list">
      {p.documents.map((d) => (
        <SideRow
          key={d.id}
          title={d.title}
          subtitle={d.filename}
          active={p.previewId === d.id}
          onSelect={() => p.onSelectDoc(d)}
          onDelete={(e) => p.onDeleteDoc(d.id, e)}
        />
      ))}
    </div>
  );
}
