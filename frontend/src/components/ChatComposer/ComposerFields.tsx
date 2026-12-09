import type { RefObject } from "react";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  fileRef: RefObject<HTMLInputElement | null>;
  input: string;
  setInput: (v: string) => void;
  setPendingFile: (f: File | null) => void;
  loading: boolean;
  canSend: boolean;
};

export function ComposerFields(p: Props) {
  return (
    <div className="composer-row">
      <input
        ref={p.fileRef}
        type="file"
        className="file-input"
        accept=".txt,.md,.pdf,.csv,.tsv,.xlsx,.xlsm,.json,.py,text/*,image/*,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel"
        disabled={p.loading}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) p.setPendingFile(f);
        }}
      />
      <GhostButton disabled={p.loading} onClick={() => p.fileRef.current?.click()}>
        Fichier
      </GhostButton>
      <input
        value={p.input}
        onChange={(e) => p.setInput(e.target.value)}
        placeholder="note que… / question…"
        disabled={p.loading}
        autoComplete="off"
      />
      <button type="submit" disabled={p.loading || !p.canSend}>
        Envoyer
      </button>
    </div>
  );
}
