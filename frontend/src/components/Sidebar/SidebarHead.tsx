import type { SidebarTab } from "../../types/chat";
import { SidebarBrand } from "../SidebarBrand/SidebarBrand";
import { SidebarNav } from "../SidebarNav/SidebarNav";

type Props = {
  tab: SidebarTab;
  onCollapse: () => void;
  onNewChat: () => void;
  onChats: () => void;
  onDocs: () => void;
  onRelations: () => void;
  onSelfImprove: () => void;
};

export function SidebarHead(p: Props) {
  return (
    <div className="side-head">
      <SidebarBrand onCollapse={p.onCollapse} />
      <SidebarNav
        tab={p.tab}
        onNewChat={p.onNewChat}
        onChats={p.onChats}
        onDocs={p.onDocs}
        onRelations={p.onRelations}
        onSelfImprove={p.onSelfImprove}
      />
    </div>
  );
}
