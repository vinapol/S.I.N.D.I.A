import { useEffect, useRef } from "react";
import type { Msg } from "../../types/chat";
import { MessageBubble } from "../MessageBubble/MessageBubble";
import "./MessageThread.css";

type Props = {
  messages: Msg[];
  loading: boolean;
  onMailExchange?: (ex: { userText: string; reply: string }) => void;
};

export function MessageThread({ messages, loading, onMailExchange }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  return (
    <main className="thread" aria-live="polite">
      {messages.map((msg) => (
        <MessageBubble
          key={msg.id}
          msg={msg}
          onMailExchange={onMailExchange}
        />
      ))}
      {loading ? (
        <MessageBubble
          msg={{ id: "pending", role: "assistant", text: "…" }}
          pending
        />
      ) : null}
      <div ref={bottomRef} />
    </main>
  );
}
