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
          accept=".txt,.md,.pdf,.csv,.json,.py,text/*,image/*"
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
