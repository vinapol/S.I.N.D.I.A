import type { MouseEvent } from "react";
import type { DocumentSummary } from "../../api/documents";
import type {
  DeclRel,
  Fact,
  InstanceRel,
  PairRel,
  SetOpRel,
  SubsetRel,
} from "../../api/memory";
import type { SessionSummary } from "../../api/sessions";
import type { SidebarTab } from "../../types/chat";

export type SideListProps = {
  tab: SidebarTab;
  sessions: SessionSummary[];
  documents: DocumentSummary[];
  facts?: Fact[];
  subsets?: SubsetRel[];
  instances?: InstanceRel[];
  setOps?: SetOpRel[];
  decls?: DeclRel[];
  pairs?: PairRel[];
  sessionId: string;
  previewId?: string | null;
  onSelectSession: (id: string) => void;
  onDeleteSession: (id: string, e: MouseEvent) => void;
  onSelectDoc: (doc: DocumentSummary) => void;
  onDeleteDoc: (id: string, e: MouseEvent) => void;
};
