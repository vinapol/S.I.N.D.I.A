export type Msg = {
  id: string;
  role: "user" | "assistant";
  text: string;
  intent?: string;
};

export type SidebarTab = "chats" | "docs" | "memory" | "relations";

export function turnsToMessages(
  turns: Array<{ role: string; content: string; intent?: string }>,
): Msg[] {
  return turns.map((t) => ({
    id: crypto.randomUUID(),
    role: t.role === "assistant" ? "assistant" : "user",
    text: t.content,
    intent: t.intent,
  }));
}
