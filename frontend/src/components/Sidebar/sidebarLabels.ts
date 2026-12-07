import type { SidebarTab } from "../../types/chat";

export const SIDE_LABELS = {
  chats: "Toutes",
  docs: "Bibliothèque",
  relations: "Graphe",
  self: "Auto-amélioration",
} as const satisfies Record<SidebarTab, string>;
