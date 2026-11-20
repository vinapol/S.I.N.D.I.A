import type { MouseEvent } from "react";
import type { SessionSummary } from "../../api/sessions";
import { SideRow } from "../SideRow/SideRow";

type Props = {
  sessions: SessionSummary[];
  sessionId: string;
  onSelectSession: (id: string) => void;
  onDeleteSession: (id: string, e: MouseEvent) => void;
};

export function SideListChats(p: Props) {
  if (!p.sessions.length) {
    return <p className="side-empty">Aucune conversation encore.</p>;
  }
  return (
    <div className="side-list">
      {p.sessions.map((s) => (
        <SideRow
          key={s.id}
          title={s.title}
          subtitle={s.preview}
          active={s.id === p.sessionId}
          onSelect={() => p.onSelectSession(s.id)}
          onDelete={(e) => p.onDeleteSession(s.id, e)}
        />
      ))}
    </div>
  );
}
