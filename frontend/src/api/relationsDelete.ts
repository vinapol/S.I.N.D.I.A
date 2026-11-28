import { DEFAULT_USER_ID } from "../lib/identity";
export async function deleteInstance(
  element: string,
  setName: string,
  userId = DEFAULT_USER_ID,
) {
  const q = new URLSearchParams({
    user_id: userId,
    element,
    set_name: setName,
  });
  const res = await fetch(`/memory/relations/instance?${q}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}
