import { useEffect, useState } from "react";
import { getSelfStatus } from "../../api/selfImprove";
import type { SidebarTab } from "../../types/chat";
import { SidebarNavItem } from "./SidebarNavItem";
import "./SidebarNav.css";

type Props = {
  tab: SidebarTab;
  onNewChat: () => void;
  onChats: () => void;
  onDocs: () => void;
  onRelations: () => void;
  onSelfImprove: () => void;
};

export function SidebarNav(p: Props) {
  const [selfOff, setSelfOff] = useState(true);

  useEffect(() => {
    let live = true;
    getSelfStatus()
      .then((st) => {
        if (live) setSelfOff(!st.enabled);
      })
      .catch(() => {
        if (live) setSelfOff(true);
      });
    return () => {
      live = false;
    };
  }, [p.tab]);

  return (
    <nav className="side-nav" aria-label="Actions">
      <SidebarNavItem icon="✎" label="Nouvelle discussion" onClick={p.onNewChat} />
      <SidebarNavItem
        icon="◷"
        label="Conversations"
        active={p.tab === "chats"}
        onClick={p.onChats}
      />
      <SidebarNavItem
        icon="▦"
        label="Documents"
        active={p.tab === "docs"}
        onClick={p.onDocs}
      />
      <SidebarNavItem
        icon="⊆"
        label="Relations"
        active={p.tab === "relations"}
        onClick={p.onRelations}
      />
      <SidebarNavItem
        icon="↻"
        label="Auto-amélioration"
        active={p.tab === "self"}
        badge={selfOff ? "OFF" : undefined}
        onClick={p.onSelfImprove}
      />
    </nav>
  );
}
