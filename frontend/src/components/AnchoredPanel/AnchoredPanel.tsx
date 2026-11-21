import { useEffect, type ReactNode } from "react";
import "./AnchoredPanel.css";

type Props = {
  title: string;
  onClose: () => void;
  children: ReactNode;
};

/** Panneau flottant ancré juste à droite de la sidebar (barre de nav). */
export function AnchoredPanel({ title, onClose, children }: Props) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <>
      <div className="anchored-backdrop" onClick={onClose} aria-hidden="true" />
      <div className="anchored-panel" role="dialog" aria-label={title}>
        <div className="anchored-head">
          <span className="anchored-title">{title}</span>
          <button
            type="button"
            className="anchored-close"
            aria-label="fermer"
            onClick={onClose}
          >
            ×
          </button>
        </div>
        <div className="anchored-body">{children}</div>
      </div>
    </>
  );
}
