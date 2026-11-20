import type { MouseEvent } from "react";
import "./SideRow.css";

type Props = {
  title: string;
  subtitle?: string;
  active?: boolean;
  onSelect: () => void;
  onDelete: (e: MouseEvent) => void;
};

export function SideRow({
  title,
  subtitle,
  active,
  onSelect,
  onDelete,
}: Props) {
  return (
    <div className={active ? "side-row active" : "side-row"}>
      <button
        type="button"
        className="side-item"
        onClick={onSelect}
        title={subtitle || title}
      >
        <span className="side-item-title">{title}</span>
      </button>
      <button
        type="button"
        className="side-del"
        aria-label={`Supprimer ${title}`}
        title="Supprimer"
        onClick={onDelete}
      >
        ×
      </button>
    </div>
  );
}
