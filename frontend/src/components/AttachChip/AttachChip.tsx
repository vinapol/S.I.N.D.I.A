import "./AttachChip.css";

type Props = { name: string; disabled?: boolean; onClear: () => void };

export function AttachChip({ name, disabled, onClear }: Props) {
  return (
    <div className="attach-chip" role="status">
      <span className="attach-name" title={name}>
        {name}
      </span>
      <button
        type="button"
        className="attach-clear"
        disabled={disabled}
        onClick={onClear}
        aria-label="Retirer le fichier"
      >
        ×
      </button>
    </div>
  );
}
