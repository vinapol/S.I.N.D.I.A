import "./EdgeArrow.css";

type Props = { onOpen: () => void };

export function EdgeArrow({ onOpen }: Props) {
  return (
    <button
      type="button"
      className="edge-arrow"
      onClick={onOpen}
      aria-label="Ouvrir la barre latérale"
      title="Ouvrir"
    >
      ›
    </button>
  );
}
