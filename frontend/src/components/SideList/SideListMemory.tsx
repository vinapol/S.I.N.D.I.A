import type { Fact } from "../../api/memory";

type Props = { facts: Fact[] };

export function SideListMemory({ facts }: Props) {
  if (!facts.length) {
    return <p className="side-empty">Aucun fait encore.</p>;
  }
  return (
    <div className="side-list">
      {facts.slice(0, 40).map((f) => (
        <div key={f.id} className="side-row">
          <span className="side-item side-item-title" title={f.content}>
            {f.content}
          </span>
        </div>
      ))}
    </div>
  );
}
