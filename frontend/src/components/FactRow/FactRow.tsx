import { useState } from "react";
import type { Fact } from "../../api/memory";
import { FactRowEdit } from "./FactRowEdit";
import { FactRowView } from "./FactRowView";
import "./FactRow.css";

type Props = {
  fact: Fact;
  busy?: boolean;
  onSave: (id: string, content: string) => void;
  onDelete: (id: string) => void;
  onResolve: (id: string) => void;
};

export function FactRow({ fact, busy, onSave, onDelete, onResolve }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(fact.content);

  if (editing) {
    return (
      <FactRowEdit
        draft={draft}
        setDraft={setDraft}
        busy={busy}
        onSave={() => {
          onSave(fact.id, draft.trim());
          setEditing(false);
        }}
        onCancel={() => {
          setDraft(fact.content);
          setEditing(false);
        }}
      />
    );
  }

  return (
    <FactRowView
      fact={fact}
      busy={busy}
      onEdit={() => setEditing(true)}
      onDelete={() => {
        if (confirm("Supprimer ce fait ?")) onDelete(fact.id);
      }}
      onResolve={() => onResolve(fact.id)}
    />
  );
}
