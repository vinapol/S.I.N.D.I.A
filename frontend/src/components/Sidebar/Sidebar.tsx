import { SideList } from "../SideList/SideList";
import { SIDE_LABELS } from "./sidebarLabels";
import type { SidebarProps } from "./sidebarProps";
import { SidebarHead } from "./SidebarHead";
import { ToolsPanel } from "../ToolsPanel/ToolsPanel";
import { McpPanel } from "../McpPanel/McpPanel";
import { SysPanel } from "../SysPanel/SysPanel";
import { DEFAULT_USER_ID } from "../../lib/identity";
import "./Sidebar.css";

export function Sidebar(p: SidebarProps) {
  return (
    <aside className="sidebar" aria-label="Bibliothèque">
      <SidebarHead {...p} />
      <div className="side-section-label">{SIDE_LABELS[p.tab]}</div>
      <div className="side-scroll">
        <SideList {...p} />
      </div>
      <div className="side-actions">
        <ToolsPanel />
        <McpPanel />
        <SysPanel />
      </div>
      <div className="side-foot">
        <p className="side-user" title={p.sessionId}>
          {DEFAULT_USER_ID} · {p.sessionId.slice(0, 8)}
        </p>
      </div>
    </aside>
  );
}
