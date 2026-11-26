import { useState, type FormEvent, type MouseEvent } from "react";
import type { SessionSummary } from "../api/sessions";
import { formatDateFr } from "../lib/dates";

type Props = {
  open: boolean;
  sessions: SessionSummary[];
  sessionId: string;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string, e: MouseEvent) => void;
  onRename: (id: string, title: string) => void | Promise<void>;
  onClose: () => void;
};

export function ConvPopover(p: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");

  if (!p.open) return null;

  function startEdit(s: SessionSummary, e: MouseEvent) {
    e.stopPropagation();
    setEditingId(s.id);
    setDraft(s.title || s.preview || "");
  }

  async function commitEdit(e?: FormEvent) {
    e?.preventDefault();
    const id = editingId;
    if (!id) return;
    const title = draft.trim();
    setEditingId(null);
    if (!title) return;
    await p.onRename(id, title);
  }

  return (
    <div
      className="popover conv-panel"
      id="conv-panel"
      role="dialog"
      aria-label="Conversations"
    >
      <div className="conv-panel-head">
        <span className="conv-panel-title">Conversations</span>
        <button
          type="button"
          className="btn-new"
          onClick={() => {
            void p.onNew();
            p.onClose();
          }}
        >
          + Nouvelle
        </button>
      </div>
      <div className="conv-list" role="listbox" aria-label="Historique">
        {p.sessions.length === 0 ? (
          <p style={{ padding: 12, color: "var(--text-dim)", fontSize: 13 }}>
            Aucune conversation encore. Envoyez un message pour en créer une.
          </p>
        ) : (
          p.sessions.map((s) => (
            <div
              key={s.id}
              className="conv-item"
              role="option"
              aria-current={s.id === p.sessionId}
            >
              {editingId === s.id ? (
                <form className="conv-item-main" onSubmit={(e) => void commitEdit(e)}>
                  <input
                    className="conv-item-edit"
                    value={draft}
                    autoFocus
                    aria-label="Nouveau titre"
                    onChange={(e) => setDraft(e.target.value)}
                    onBlur={() => void commitEdit()}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setEditingId(null);
                    }}
                  />
                </form>
              ) : (
                <button
                  type="button"
                  className="conv-item-main"
                  onClick={() => {
                    p.onSelect(s.id);
                    p.onClose();
                  }}
                  onDoubleClick={(e) => startEdit(s, e)}
                  title="Double-clic pour renommer"
                >
                  <span className="conv-item-title od-clamp-2">
                    {s.title || s.preview || `Session ${s.id.slice(0, 8)}`}
                  </span>
                  <span className="conv-item-time">
                    {formatDateFr(s.updated_at || s.created_at)}
                    {s.turn_count != null ? ` · ${s.turn_count} tours` : ""}
                  </span>
                </button>
              )}
              <button
                type="button"
                className="conv-item-ren"
                title="Renommer"
                aria-label="Renommer la conversation"
                onClick={(e) => startEdit(s, e)}
              >
                ✎
              </button>
              <button
                type="button"
                className="conv-item-del"
                title="Supprimer"
                aria-label="Supprimer la conversation"
                onClick={(e) => p.onDelete(s.id, e)}
              >
                ×
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
