import { useState } from "react";
import { createSession } from "../api/index";
import type { SidebarTab } from "../types/chat";
import type { Msg } from "../types/chat";

type Opts = {
  sessionId: string;
  adopt: (id: string) => void;
  setMessages: React.Dispatch<React.SetStateAction<Msg[]>>;
  setPendingFile: (f: File | null) => void;
  setInput: (v: string) => void;
  loading: boolean;
  refresh: () => Promise<void>;
};

export function useAppNav(o: Opts) {
  const [tab, setTab] = useState<SidebarTab>("chats");
  const [sidebarOpen, setSidebarOpen] = useState(true);

  async function onNewChat() {
    const res = await createSession();
    if (!res.ok || !res.data?.id) return;
    o.adopt(res.data.id);
    o.setMessages([]);
    o.setPendingFile(null);
    o.setInput("");
    setTab("chats");
    await o.refresh();
  }

  function selectSession(id: string) {
    if (id === o.sessionId || o.loading) return;
    setTab("chats");
    o.adopt(id);
    o.setPendingFile(null);
    o.setInput("");
  }

  return { tab, setTab, sidebarOpen, setSidebarOpen, onNewChat, selectSession };
}
