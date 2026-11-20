import type { Msg } from "../../types/chat";
import "./MessageBubble.css";

type Props = { msg: Msg; pending?: boolean };

export function MessageBubble({ msg, pending }: Props) {
  const cls = ["bubble", msg.role, pending ? "pending" : ""]
    .filter(Boolean)
    .join(" ");
  return (
    <article className={cls}>
      <pre className="bubble-text">{msg.text}</pre>
    </article>
  );
}
