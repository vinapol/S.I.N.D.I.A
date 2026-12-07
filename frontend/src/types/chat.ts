export type Msg = {
  id: string;
  role: "user" | "assistant";
  text: string;
  intent?: string;
};

export type SidebarTab = "chats" | "docs" | "relations" | "self";

export function turnsToMessages(
  turns: Array<{ role: string; content: string; intent?: string }>,
  sessionId?: string | null,
): Msg[] {
  const prefix = (sessionId || "session").trim() || "session";
  return turns.map((t, i) => ({
    id: `${prefix}:t${i}`,
    role: t.role === "assistant" ? "assistant" : "user",
    text: t.content,
    intent: t.intent,
  }));
}
