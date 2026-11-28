import { FormEvent, useState } from "react";
import { AccentButton } from "../AccentButton/AccentButton";
import "./FactAdd.css";

type Props = { busy?: boolean; onAdd: (content: string) => void };

export function FactAdd({ busy, onAdd }: Props) {
  const [value, setValue] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    const v = value.trim();
    if (!v || busy) return;
    onAdd(v);
    setValue("");
  }

  return (
    <form className="fact-add" onSubmit={submit}>
      <input
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="Nouveau fait… (ex. je travaille à Paris)"
        disabled={busy}
      />
      <AccentButton type="submit" disabled={busy || !value.trim()}>
        Ajouter
      </AccentButton>
    </form>
  );
}
