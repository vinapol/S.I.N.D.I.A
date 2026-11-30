import { useEffect, useState } from "react";
import { getSession } from "../api/index";
import { getSessionId, setSessionId } from "../session";
import { turnsToMessages, type Msg } from "../types/chat";

export function useChatSession() {
  const [sessionId, setId] = useState(() => getSessionId());
  const [messages, setMessages] = useState<Msg[]>([]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await getSession(sessionId);
        if (cancelled) return;
        setMessages(
          res.ok && res.data?.turns?.length
            ? turnsToMessages(res.data.turns, sessionId)
            : [],
        );
      } catch {
        if (!cancelled) setMessages([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sessionId]);

  function adopt(id: string) {
    setSessionId(id);
    setId(id);
  }

  return { sessionId, messages, setMessages, adopt };
}
