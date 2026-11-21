import { FormEvent, useRef, useState } from "react";
import { AttachChip } from "../AttachChip/AttachChip";
import { ComposerFields } from "./ComposerFields";
import { isVoiceOn, setVoiceOn } from "../../api/voice";
import "./ChatComposer.css";

type Props = {
  input: string;
  setInput: (v: string) => void;
  pendingFile: File | null;
  setPendingFile: (f: File | null) => void;
  loading: boolean;
  onSubmit: (e: FormEvent) => void;
};

export function ChatComposer(p: Props) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [voice, setVoice] = useState(isVoiceOn());
  const canSend = Boolean(p.input.trim() || p.pendingFile);
  return (
    <form className="composer" onSubmit={p.onSubmit}>
      <button
        type="button"
        className={`composer-voice${voice ? " on" : ""}`}
        title={voice ? "Voix active (Pocket TTS)" : "Voix coupée"}
        aria-pressed={voice}
        onClick={() => {
          const on = !voice;
          setVoice(on);
          setVoiceOn(on);
        }}
      >
        Voix : {voice ? "ON" : "OFF"}
      </button>
      {p.pendingFile ? (
        <AttachChip
          name={p.pendingFile.name}
          disabled={p.loading}
          onClear={() => {
            p.setPendingFile(null);
            if (fileRef.current) fileRef.current.value = "";
          }}
        />
      ) : null}
      <ComposerFields
        fileRef={fileRef}
        input={p.input}
        setInput={p.setInput}
        setPendingFile={p.setPendingFile}
        loading={p.loading}
        canSend={canSend}
      />
    </form>
  );
}
