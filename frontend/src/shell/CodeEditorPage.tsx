import type { useProjects } from "../hooks/useProjects";
import { CodeEditorPanel } from "../components/CodeEditor/CodeEditorPanel";
import "./CodeEditorPage.css";

type ProjectsHook = ReturnType<typeof useProjects>;

type Props = {
  projects: ProjectsHook;
  onBack: () => void;
};

export function CodeEditorPage({ projects, onBack }: Props) {
  const title = projects.active?.name
    ? `Code · ${projects.active.name}`
    : "Éditeur Code";

  return (
    <div className="code-page" role="main" aria-label={title}>
      <header className="code-page-head">
        <button type="button" className="code-page-back" onClick={onBack}>
          ← Workspace
        </button>
        <strong className="code-page-title">{title}</strong>
        <span className="code-page-badge">page éditeur</span>
      </header>
      <div className="code-page-body">
        <CodeEditorPanel projects={projects} autoFocusChat showConsole />
      </div>
    </div>
  );
}
