import "./SidebarBrand.css";

type Props = { onCollapse: () => void };

export function SidebarBrand({ onCollapse }: Props) {
  return (
    <div className="side-brand">
      <div className="side-brand-text">
        <p className="side-brand-name">S.I.N.D.I.A</p>
        <p className="side-brand-sub">Symbolique · déterministe</p>
      </div>
      <button
        type="button"
        className="side-icon-btn"
        onClick={onCollapse}
        aria-label="Réduire la barre"
        title="Réduire"
      >
        ‹
      </button>
    </div>
  );
}
