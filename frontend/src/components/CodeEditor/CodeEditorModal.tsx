import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import type { useProjects } from "../../hooks/useProjects";
import { CodeEditorPanel } from "./CodeEditorPanel";
import "./CodeEditorModal.css";

type ProjectsHook = ReturnType<typeof useProjects>;

type Props = {
  projects?: ProjectsHook;
  onClose: () => void;
};

export function CodeEditorModal({ projects, onClose }: Props) {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      const t = e.target as HTMLElement | null;
      if (
        t &&
        (t.tagName === "TEXTAREA" ||
          t.tagName === "INPUT" ||
          t.isContentEditable ||
          t.closest(".monaco-editor"))
      ) {
        return;
      }
      onCloseRef.current();
    }
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, []);

  const title = projects?.active?.name
    ? `Code · ${projects.active.name}`
    : "Éditeur Code";

  return createPortal(
    <div className="code-modal-root" role="presentation">
      <div
        className="code-modal-scrim"
        aria-hidden="true"
        onClick={() => onCloseRef.current()}
      />
      <div
        className="code-modal-panel"
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <header className="code-modal-head">
          <strong className="code-modal-title">{title}</strong>
          <button
            type="button"
            className="code-modal-close"
            onClick={() => onCloseRef.current()}
          >
            Fermer
          </button>
        </header>
        <div className="code-modal-body">
          <CodeEditorPanel projects={projects} autoFocusChat />
        </div>
      </div>
    </div>,
    document.body,
  );
}
