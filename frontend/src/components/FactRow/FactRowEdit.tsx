import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  draft: string;
  setDraft: (v: string) => void;
  busy?: boolean;
  onSave: () => void;
  onCancel: () => void;
};

export function FactRowEdit({ draft, setDraft, busy, onSave, onCancel }: Props) {
  return (
    <article className="fact-row editing">
      <textarea
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        rows={3}
        disabled={busy}
      />
      <div className="fact-actions">
        <GhostButton disabled={busy || !draft.trim()} onClick={onSave}>
          Sauver
        </GhostButton>
        <GhostButton disabled={busy} onClick={onCancel}>
          Annuler
        </GhostButton>
      </div>
    </article>
  );
}
