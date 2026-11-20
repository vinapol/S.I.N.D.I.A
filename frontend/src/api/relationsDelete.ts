export async function deleteInstance(
  element: string,
  setName: string,
  userId = "moise",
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
