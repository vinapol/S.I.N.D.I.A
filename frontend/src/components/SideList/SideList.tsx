import { SideListChats } from "./SideListChats";
import { SideListDocs } from "./SideListDocs";
import { SideListRelations } from "./SideListRelations";
import type { SideListProps } from "./sideListProps";
import "./SideList.css";

export function SideList(p: SideListProps) {
  if (p.tab === "self") {
    return (
      <p className="side-empty" style={{ padding: "0.75rem 1rem", opacity: 0.7 }}>
        Panneau auto-amélioration à droite.
      </p>
    );
  }
  if (p.tab === "chats") return <SideListChats {...p} />;
  if (p.tab === "docs") return <SideListDocs {...p} />;
  if (p.tab === "relations") {
    return (
      <SideListRelations
        subsets={p.subsets || []}
        instances={p.instances || []}
        setOps={p.setOps}
        decls={p.decls}
        pairs={p.pairs}
      />
    );
  }
  return <SideListChats {...p} />;
}
