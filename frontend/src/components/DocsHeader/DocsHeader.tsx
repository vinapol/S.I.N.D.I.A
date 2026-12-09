import { useRef } from "react";
import { AccentButton } from "../AccentButton/AccentButton";
import "./DocsHeader.css";

type Props = { busy: boolean; onImport: (file: File | null) => void };

export function DocsHeader({ busy, onImport }: Props) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <header className="docs-top">
      <div>
        <h1 className="docs-title">Documents</h1>
        <p className="docs-sub">Lecture et gestion des fichiers originaux</p>
      </div>
      <div className="docs-top-actions">
        <input
          ref={ref}
          type="file"
          className="file-input"
          accept=".txt,.md,.pdf,.csv,.tsv,.xlsx,.xlsm,.json,.py,text/*,image/*,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
          disabled={busy}
          onChange={(e) => onImport(e.target.files?.[0] ?? null)}
        />
        <AccentButton disabled={busy} onClick={() => ref.current?.click()}>
          Importer
        </AccentButton>
      </div>
    </header>
  );
}
