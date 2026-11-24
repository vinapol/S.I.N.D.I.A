import type { FormEvent } from "react";
import type { Msg } from "../../types/chat";
import { ChatComposer } from "../ChatComposer/ChatComposer";
import { MessageThread } from "../MessageThread/MessageThread";
import "./ChatView.css";

type Props = {
  sessionId: string;
  messages: Msg[];
  loading: boolean;
  input: string;
  setInput: (v: string) => void;
  pendingFile: File | null;
  setPendingFile: (f: File | null) => void;
  onSubmit: (e: FormEvent) => void;
  onMailExchange?: (ex: { userText: string; reply: string }) => void;
};

export function ChatView(p: Props) {
  return (
    <div className="shell shell-chat">
      <header className="chat-top">
        <p className="user-pill" title={p.sessionId}>
          session {p.sessionId.slice(0, 8)}
        </p>
      </header>
      <MessageThread
        messages={p.messages}
        loading={p.loading}
        onMailExchange={p.onMailExchange}
      />
      <ChatComposer
        input={p.input}
        setInput={p.setInput}
        pendingFile={p.pendingFile}
        setPendingFile={p.setPendingFile}
        loading={p.loading}
        onSubmit={p.onSubmit}
      />
    </div>
  );
}
