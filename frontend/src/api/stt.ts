import { DEFAULT_USER_ID } from "../lib/identity";

export type SttResult = {
  ok: boolean;
  text?: string;
  summary?: string;
  error?: string;
  backend?: string;
  data?: Array<{ text?: string }>;
};

/** Upload audio (webm/wav…) → transcription Whisper. */
export async function transcribeAudio(
  blob: Blob,
  opts?: { filename?: string; language?: string; userId?: string },
): Promise<SttResult> {
  const fd = new FormData();
  fd.append(
    "file",
    blob,
    opts?.filename || `clip.${blob.type.includes("wav") ? "wav" : "webm"}`,
  );
  fd.append("user_id", opts?.userId || DEFAULT_USER_ID);
  if (opts?.language) fd.append("language", opts.language);
  const res = await fetch("/stt", { method: "POST", body: fd });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const json = (await res.json()) as SttResult;
  const text =
    json.text ||
    json.data?.[0]?.text ||
    json.summary ||
    "";
  return { ...json, text: text.trim() };
}
