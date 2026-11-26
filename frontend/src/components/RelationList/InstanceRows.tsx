import { useMemo, useState } from "react";
import type { InstanceRel } from "../../api/memory";
import { GhostButton } from "../GhostButton/GhostButton";

type Props = {
  instances: InstanceRel[];
  busy?: boolean;
  onDelete: (element: string, setName: string) => void;
};

type SortOpt = "alpha" | "poids";

function fmtPoids(p: number | undefined): string {
  const n = typeof p === "number" && Number.isFinite(p) ? p : 1;
  return (Math.round(n * 100) / 100).toFixed(2);
}

export function InstanceRows({ instances, busy, onDelete }: Props) {
  const [sort, setSort] = useState<SortOpt>("poids");
  const [filterSet, setFilterSet] = useState("");

  const sets = useMemo(() => {
    const s = new Set(instances.map((r) => r.set_name));
    return [...s].sort();
  }, [instances]);

  const rows = useMemo(() => {
    let list = instances;
    if (filterSet) {
      list = list.filter((r) => r.set_name === filterSet);
    }
    const copy = [...list];
    if (sort === "poids") {
      copy.sort(
        (a, b) =>
          (b.poids ?? 1) - (a.poids ?? 1) ||
          a.element.localeCompare(b.element) ||
          a.set_name.localeCompare(b.set_name),
      );
    } else {
      copy.sort(
        (a, b) =>
          a.element.localeCompare(b.element) ||
          a.set_name.localeCompare(b.set_name),
      );
    }
    return copy;
  }, [instances, sort, filterSet]);

  if (!instances.length) return <p className="rel-empty">Aucun</p>;

  return (
    <>
      <div className="rel-toolbar">
        <label>
          Tri{" "}
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as SortOpt)}
          >
            <option value="poids">Poids ↓</option>
            <option value="alpha">Alphabétique</option>
          </select>
        </label>
        <label>
          Ensemble{" "}
          <select
            value={filterSet}
            onChange={(e) => setFilterSet(e.target.value)}
          >
            <option value="">Tous ({instances.length})</option>
            {sets.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
      </div>
      {rows.map((r) => (
        <div key={`${r.element}|${r.set_name}`} className="rel-row">
          <span>
            <strong>{r.element}</strong> ∈ {r.set_name}
          </span>
          <span
            className="rel-poids"
            title={`Poids d’appartenance ${r.element} ∈ ${r.set_name}`}
          >
            ×{fmtPoids(r.poids)}
          </span>
          <GhostButton
            danger
            disabled={busy}
            onClick={() => onDelete(r.element, r.set_name)}
          >
            ×
          </GhostButton>
        </div>
      ))}
    </>
  );
}
