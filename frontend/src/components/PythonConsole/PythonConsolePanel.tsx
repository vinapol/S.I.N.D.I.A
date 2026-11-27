import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { runPython } from "../../api/runPython";
import "./PythonConsolePanel.css";

type HistLine =
  | { kind: "in"; text: string }
  | { kind: "out"; text: string }
  | { kind: "err"; text: string }
  | { kind: "meta"; text: string };

type Props = {
  seedCode?: string;
  compact?: boolean;
  /** Chemin absolu du fichier ouvert dans l’éditeur (.py). */
  filePath?: string | null;
  /** Contenu éditeur (évite relecture disque si fourni). */
  fileContent?: string | null;
};

export function PythonConsolePanel({
  seedCode,
  compact = false,
  filePath = null,
  fileContent = null,
}: Props) {
  const [code, setCode] = useState(
    seedCode?.trim() || "print('hello sindia')\n",
  );
  const [hist, setHist] = useState<HistLine[]>([]);
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);
  const taRef = useRef<HTMLTextAreaElement | null>(null);

  const canRunFile = Boolean(filePath?.endsWith(".py"));

  useEffect(() => {
    if (seedCode?.trim()) setCode(seedCode);
  }, [seedCode]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [hist, busy]);

  const appendResult = useCallback(
    async (label: string, body: { code?: string; path?: string }) => {
      setBusy(true);
      setHist((h) => [...h, { kind: "in", text: label }]);
      try {
        const out = await runPython(body.code || "", {
          path: body.path,
        });
        if (out.stdout?.trim()) {
          setHist((h) => [...h, { kind: "out", text: out.stdout!.trimEnd() }]);
        }
        if (!out.ok) {
          const msg = [out.error || out.stderr || out.verdict || "échec", out.hint]
            .filter(Boolean)
            .join("\n");
          setHist((h) => [...h, { kind: "err", text: msg.trimEnd() }]);
        } else if (!out.stdout?.trim()) {
          setHist((h) => [
            ...h,
            {
              kind: "meta",
              text: `ok${out.duration_ms != null ? ` · ${out.duration_ms} ms` : ""}`,
            },
          ]);
        } else if (out.duration_ms != null) {
          setHist((h) => [...h, { kind: "meta", text: `${out.duration_ms} ms` }]);
        }
      } catch (err) {
        setHist((h) => [
          ...h,
          {
            kind: "err",
            text: err instanceof Error ? err.message : "erreur réseau",
          },
        ]);
      } finally {
        setBusy(false);
        requestAnimationFrame(() => taRef.current?.focus());
      }
    },
    [],
  );

  const run = useCallback(
    async (e?: FormEvent) => {
      e?.preventDefault();
      const src = code.trim();
      if (!src || busy) return;
      // « python generate_password.py » → path si possible
      const shell = src.match(/^\s*(?:python3?|py)\s+(\S+\.py)\s*$/i);
      if (shell) {
        const asked = shell[1];
        const abs =
          filePath &&
          (filePath.endsWith(`/${asked}`) ||
            filePath.endsWith(asked) ||
            asked === filePath)
            ? filePath
            : asked;
        // Prefer buffer if same open file
        if (
          filePath &&
          fileContent != null &&
          (abs === filePath || filePath.endsWith(`/${asked}`))
        ) {
          await appendResult(`# fichier ${asked}`, { code: fileContent });
          return;
        }
        await appendResult(`# fichier ${asked}`, { path: abs });
        return;
      }
      await appendResult(src, { code: src });
    },
    [appendResult, busy, code, fileContent, filePath],
  );

  const runOpenFile = useCallback(async () => {
    if (!canRunFile || busy || !filePath) return;
    if (fileContent != null && fileContent.trim()) {
      await appendResult(`# ${filePath}`, { code: fileContent });
      return;
    }
    await appendResult(`# ${filePath}`, { path: filePath });
  }, [appendResult, busy, canRunFile, fileContent, filePath]);

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      void run();
    }
  }

  return (
    <div className={`pycon-panel${compact ? " is-compact" : ""}`}>
      <div className="pycon-panel-head">
        <span>Console Python</span>
        <span className="pycon-panel-hint">sandbox · Ctrl/⌘+Entrée</span>
        <button
          type="button"
          className="pycon-panel-clear"
          onClick={() => setHist([])}
          disabled={busy || hist.length === 0}
        >
          Effacer
        </button>
        {canRunFile ? (
          <button
            type="button"
            className="pycon-panel-file"
            onClick={() => void runOpenFile()}
            disabled={busy}
            title={filePath || ""}
          >
            Exécuter le fichier
          </button>
        ) : null}
      </div>
      <div className="pycon-panel-hist" aria-live="polite">
        {hist.length === 0 ? (
          <p className="pycon-panel-empty">
            Colle du code, ou ouvre un .py puis « Exécuter le fichier ».
            ({"`python script.py`"} est aussi accepté.)
          </p>
        ) : (
          hist.map((line, i) => (
            <pre key={i} className={`pycon-panel-line pycon-panel-${line.kind}`}>
              {line.kind === "in" ? ">>> " : ""}
              {line.text}
            </pre>
          ))
        )}
        <div ref={endRef} />
      </div>
      <form className="pycon-panel-form" onSubmit={run}>
        <textarea
          ref={taRef}
          className="pycon-panel-input"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={onKeyDown}
          spellCheck={false}
          rows={compact ? 3 : 5}
          placeholder={"print(2 + 2)  ou  python generate_password.py"}
          disabled={busy}
        />
        <button type="submit" className="pycon-panel-run" disabled={busy || !code.trim()}>
          {busy ? "…" : "Exécuter"}
        </button>
      </form>
    </div>
  );
}
