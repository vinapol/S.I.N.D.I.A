import type { ReactNode } from "react";
import type { Msg } from "../../types/chat";
import "./MessageBubble.css";

type Props = { msg: Msg; pending?: boolean };

type Part =
  | { kind: "text"; text: string }
  | { kind: "code"; lang: string; code: string };

/** Découpe le message en texte + blocs ```lang ... ```. */
function splitCodeFences(raw: string): Part[] {
  const parts: Part[] = [];
  const re = /```([a-zA-Z0-9_+-]*)\s*\n?([\s\S]*?)```/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(raw)) !== null) {
    if (m.index > last) {
      parts.push({ kind: "text", text: raw.slice(last, m.index) });
    }
    parts.push({
      kind: "code",
      lang: (m[1] || "code").toLowerCase(),
      code: m[2].replace(/\n$/, ""),
    });
    last = m.index + m[0].length;
  }
  if (last < raw.length) {
    parts.push({ kind: "text", text: raw.slice(last) });
  }
  return parts.length > 0 ? parts : [{ kind: "text", text: raw }];
}

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const label = lang === "code" ? "snippet" : lang;
  return (
    <div className="bubble-code">
      <div className="bubble-code-bar">
        <span className="bubble-code-dots" aria-hidden="true">
          <i />
          <i />
          <i />
        </span>
        <span className="bubble-code-lang">{label}</span>
      </div>
      <pre className="bubble-code-body">
        <code>{code}</code>
      </pre>
    </div>
  );
}

export function MessageBubble({ msg, pending }: Props) {
  const cls = ["bubble", msg.role, pending ? "pending" : ""]
    .filter(Boolean)
    .join(" ");

  const parts = splitCodeFences(msg.text);
  const hasCode = parts.some((p) => p.kind === "code");

  let body: ReactNode;
  if (!hasCode) {
    body = <pre className="bubble-text">{msg.text}</pre>;
  } else {
    body = (
      <div className="bubble-rich">
        {parts.map((p, i) =>
          p.kind === "text" ? (
            p.text.trim() ? (
              <pre key={i} className="bubble-text">
                {p.text.replace(/^\n+|\n+$/g, "")}
              </pre>
            ) : null
          ) : (
            <CodeBlock key={i} lang={p.lang} code={p.code} />
          ),
        )}
      </div>
    );
  }

  return <article className={cls}>{body}</article>;
}
