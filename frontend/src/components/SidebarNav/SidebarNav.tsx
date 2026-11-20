import type { SidebarTab } from "../../types/chat";
import { SidebarNavItem } from "./SidebarNavItem";
import "./SidebarNav.css";

type Props = {
  tab: SidebarTab;
  onNewChat: () => void;
  onChats: () => void;
  onDocs: () => void;
  onMemory: () => void;
  onRelations: () => void;
};

export function SidebarNav(p: Props) {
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
        icon="◇"
        label="Mémoire"
        active={p.tab === "memory"}
        onClick={p.onMemory}
      />
      <SidebarNavItem
        icon="⊆"
        label="Relations"
        active={p.tab === "relations"}
        onClick={p.onRelations}
      />
    </nav>
  );
}
