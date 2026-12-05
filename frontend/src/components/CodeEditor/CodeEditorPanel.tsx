import Editor from "@monaco-editor/react";
import { ensureMonaco } from "./monacoSetup";

ensureMonaco();
import {
  FormEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  listLocalFiles,
  readLocalFile,
  writeLocalFile,
  type FileTreeEntry,
} from "../../api/files";
import {
  loadCodeChatHistory,
  sendCodeChat,
  type CodeChatTurn,
} from "../../api/codeChat";
import { setLlmMode } from "../../api/llmRuntime";
import type { useProjects } from "../../hooks/useProjects";
import { PythonConsolePanel } from "../PythonConsole/PythonConsolePanel";
import "./CodeEditorPanel.css";
import { DEFAULT_USER_ID } from "../../lib/identity";

type ProjectsHook = ReturnType<typeof useProjects>;

type Props = {
  projects?: ProjectsHook;
  userId?: string;
  autoFocusChat?: boolean;
  /** Affiche la console Python sous l’éditeur (page Code). */
  showConsole?: boolean;
};

function langFromPath(path: string): string {
  const ext = path.split(".").pop()?.toLowerCase() || "";
  const map: Record<string, string> = {
    py: "python",
    ts: "typescript",
    tsx: "typescript",
    js: "javascript",
    jsx: "javascript",
    json: "json",
    md: "markdown",
    css: "css",
    html: "html",
    sql: "sql",
    yml: "yaml",
    yaml: "yaml",
    sh: "shell",
    toml: "ini",
    rs: "rust",
    go: "go",
  };
  return map[ext] || "plaintext";
}

export function CodeEditorPanel({
  projects,
  userId = DEFAULT_USER_ID,
  autoFocusChat = false,
  showConsole = false,
}: Props) {
  const active = projects?.active || null;
  const sessionId = useMemo(
    () => `code:${active?.id || "none"}`,
    [active?.id],
  );
  const chatInputRef = useRef<HTMLTextAreaElement>(null);
  const chatLogRef = useRef<HTMLDivElement>(null);

  const [tree, setTree] = useState<FileTreeEntry[]>([]);
  const [root, setRoot] = useState<string | null>(null);
  const [treeError, setTreeError] = useState<string | null>(null);
  const [path, setPath] = useState<string | null>(null);
  const [rel, setRel] = useState<string | null>(null);
  const [content, setContent] = useState("");
  const [dirty, setDirty] = useState(false);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [modeLabel, setModeLabel] = useState("code");

  const [chatInput, setChatInput] = useState("");
  const [chatTurns, setChatTurns] = useState<CodeChatTurn[]>([]);
  const [chatBusy, setChatBusy] = useState(false);
  const [thinking, setThinking] = useState<string | null>(null);

  useEffect(() => {
    if (!autoFocusChat) return;
    const t = window.setTimeout(() => {
      const el = chatInputRef.current;
      if (!el) return;
      el.focus({ preventScroll: true });
    }, 80);
    return () => window.clearTimeout(t);
  }, [autoFocusChat]);

  useEffect(() => {
    const el = chatLogRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [chatTurns, thinking]);

  // Entrée onglet → mode code ; sortie → mode chat
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const r = await setLlmMode("code", false);
        if (!cancelled) {
          setModeLabel(r.active_model || "code");
        }
      } catch {
        if (!cancelled) setModeLabel("code (bascule échouée)");
      }
    })();
    return () => {
      cancelled = true;
      void setLlmMode("chat", false);
    };
  }, []);

  const openPath = useCallback(
    async (absPath: string, relative: string) => {
      setBusy(true);
      setStatus("");
      try {
        const res = await readLocalFile(absPath, userId, 500_000);
        if (!res.ok) {
          setStatus(res.error || "lecture impossible");
          return;
        }
        setPath(absPath);
        setRel(relative);
        setContent(res.data?.[0]?.text ?? "");
        setDirty(false);
      } catch (e) {
        setStatus(e instanceof Error ? e.message : "lecture échouée");
      } finally {
        setBusy(false);
      }
    },
    [userId],
  );

  const refreshTree = useCallback(async () => {
    setTreeError(null);
    try {
      const res = await listLocalFiles({ userId });
      if (!res.ok) {
        setTreeError(res.error || "arbre indisponible");
        setTree([]);
        setRoot(null);
        return;
      }
      const entries = res.data || [];
      setTree(entries);
      setRoot(res.root || null);
      // Ouvre le document de démarrage s'il n'y a qu'un fichier texte
      if (!path) {
        const files = entries.filter((e) => e.kind === "file");
        const preferred =
          files.find((f) =>
            /^(readme\.md|main\.py|app\.tsx)$/i.test(f.name),
          ) || (files.length === 1 ? files[0] : null);
        if (preferred) {
          void openPath(preferred.path, preferred.rel);
        }
      }
    } catch (e) {
      setTreeError(e instanceof Error ? e.message : "erreur arbre");
    }
  }, [userId, path, openPath]);

  useEffect(() => {
    setPath(null);
    setRel(null);
    setContent("");
    setDirty(false);
    void refreshTree();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reset à chaque projet
  }, [active?.id, userId]);

  useEffect(() => {
    void (async () => {
      try {
        const hist = await loadCodeChatHistory(sessionId, userId);
        if (hist.ok) setChatTurns(hist.data || []);
      } catch {
        /* ignore */
      }
    })();
  }, [sessionId, userId]);

  async function openFile(entry: FileTreeEntry) {
    if (entry.kind !== "file") return;
    if (dirty && !window.confirm("Fichier modifié — abandonner les changements ?")) {
      return;
    }
    await openPath(entry.path, entry.rel);
  }

  async function saveFile() {
    if (!path) return;
    setBusy(true);
    try {
      const res = await writeLocalFile(path, content, userId);
      setStatus(res.ok ? `Sauvé : ${res.path || path}` : res.error || "échec");
      if (res.ok) setDirty(false);
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "écriture échouée");
    } finally {
      setBusy(false);
    }
  }

  async function onChat(e: FormEvent) {
    e.preventDefault();
    const msg = chatInput.trim();
    if (!msg || chatBusy) return;
    setChatInput("");
    setChatBusy(true);
    setThinking("Bascule vers qwen-coder…");
    const optimistic: CodeChatTurn = {
      id: `local-${Date.now()}`,
      role: "user",
      content: msg,
      path,
    };
    setChatTurns((t) => [...t, optimistic]);
    try {
      try {
        const sw = await setLlmMode("code", false);
        if (sw.active_model) setModeLabel(sw.active_model);
      } catch {
        /* continue */
      }
      setThinking("Réflexion en cours (génération)…");
      const res = await sendCodeChat({
        userId,
        sessionId,
        message: msg,
        path,
        fileContent: content || null,
      });
      setThinking(null);
      if (!res.ok) {
        setChatTurns((t) => [
          ...t,
          {
            id: `err-${Date.now()}`,
            role: "assistant",
            content: res.error || "échec chat code",
          },
        ]);
        return;
      }
      setChatTurns((t) => [
        ...t,
        {
          id: `asst-${Date.now()}`,
          role: "assistant",
          content: res.reply || "",
          path,
        },
      ]);
      if (res.model) setModeLabel(res.model);
      const written = (res as { written?: Array<{ path: string; abs?: string; ok?: boolean }> })
        .written;
      if (written?.some((w) => w.ok)) {
        await refreshTree();
        const first = written.find((w) => w.ok);
        if (first?.abs) {
          await openPath(first.abs, first.path);
        }
      }
    } catch (err) {
      setThinking(null);
      setChatTurns((t) => [
        ...t,
        {
          id: `err-${Date.now()}`,
          role: "assistant",
          content: err instanceof Error ? err.message : "erreur réseau",
        },
      ]);
    } finally {
      setChatBusy(false);
      setThinking(null);
      chatInputRef.current?.focus();
    }
  }

  const filesOnly = tree.filter((e) => e.kind === "file");

  return (
    <div
      className={`code-ed${showConsole ? " has-console" : ""}`}
      aria-label="Éditeur Code"
    >
      <aside className="code-ed-tree">
        <div className="code-ed-tree-head">
          <span>{active?.name || "Projet"}</span>
          <button type="button" className="code-ed-mini" onClick={() => void refreshTree()}>
            ↻
          </button>
        </div>
        {root ? (
          <p className="code-ed-root" title={root}>
            {root}
          </p>
        ) : null}
        {treeError ? <p className="code-ed-err">{treeError}</p> : null}
        <ul className="code-ed-list no-scrollbar">
          {tree.map((e) => (
            <li key={e.rel} style={{ paddingLeft: 8 + e.depth * 12 }}>
              {e.kind === "dir" ? (
                <span className="code-ed-dir">{e.name}/</span>
              ) : (
                <button
                  type="button"
                  className={
                    path === e.path ? "code-ed-file is-active" : "code-ed-file"
                  }
                  onClick={() => void openFile(e)}
                >
                  {e.name}
                </button>
              )}
            </li>
          ))}
          {filesOnly.length === 0 && !treeError ? (
            <li className="code-ed-empty">Aucun fichier — active un projet code.</li>
          ) : null}
        </ul>
      </aside>

      <section className="code-ed-main">
        <div className="code-ed-toolbar">
          <span className="code-ed-path">{rel || "Aucun fichier"}</span>
          <span className="code-ed-mode" title="Modèle Ollama actif">
            {modeLabel}
          </span>
          <button
            type="button"
            className="code-ed-save"
            disabled={!path || !dirty || busy}
            onClick={() => void saveFile()}
          >
            Sauver
          </button>
        </div>
        {status ? <p className="code-ed-status">{status}</p> : null}
        <div className="code-ed-monaco">
          <Editor
            height="100%"
            theme="vs-dark"
            language={langFromPath(path || "")}
            value={content}
            path={path || "untitled"}
            keepCurrentModel
            options={{
              fontSize: 13,
              minimap: { enabled: false },
              wordWrap: "on",
              automaticLayout: true,
              readOnly: !path,
              scrollbar: {
                verticalScrollbarSize: 0,
                horizontalScrollbarSize: 0,
                useShadows: false,
              },
              overviewRulerLanes: 0,
              hideCursorInOverviewRuler: true,
              overviewRulerBorder: false,
            }}
            onChange={(v) => {
              setContent(v ?? "");
              setDirty(true);
            }}
          />
        </div>
        {showConsole ? (
          <div className="code-ed-console">
            <PythonConsolePanel
              compact
              filePath={path?.endsWith(".py") ? path : null}
              fileContent={path?.endsWith(".py") ? content : null}
            />
          </div>
        ) : null}
      </section>

      <aside className="code-ed-chat">
        <div className="code-ed-chat-head">Chat coder</div>
        <div className="code-ed-chat-log no-scrollbar" ref={chatLogRef}>
          {chatTurns.map((t) => (
            <div
              key={t.id}
              className={
                t.role === "user" ? "code-ed-bubble user" : "code-ed-bubble asst"
              }
            >
              <pre>{t.content}</pre>
            </div>
          ))}
          {thinking ? (
            <div className="code-ed-bubble thinking" aria-live="polite">
              <span className="code-ed-think-dots" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              <span>{thinking}</span>
            </div>
          ) : null}
        </div>
        <form className="code-ed-chat-form" onSubmit={(e) => void onChat(e)}>
          <textarea
            ref={chatInputRef}
            value={chatInput}
            onChange={(e) => setChatInput(e.target.value)}
            onKeyDown={(e) => e.stopPropagation()}
            placeholder="Demande au coder…"
            rows={3}
            disabled={chatBusy}
          />
          <button type="submit" disabled={chatBusy || !chatInput.trim()}>
            {chatBusy ? "Réfléchit…" : "Envoyer"}
          </button>
        </form>
      </aside>
    </div>
  );
}
