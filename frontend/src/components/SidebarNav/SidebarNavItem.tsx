type Props = {
  icon: string;
  label: string;
  active?: boolean;
  badge?: string;
  onClick: () => void;
};

export function SidebarNavItem({ icon, label, active, badge, onClick }: Props) {
  return (
    <button
      type="button"
      className={active ? "side-nav-item on" : "side-nav-item"}
      onClick={onClick}
    >
      <span className="side-nav-ico" aria-hidden>
        {icon}
      </span>
      <span className="side-nav-label">{label}</span>
      {badge ? (
        <span className="side-nav-badge" aria-label={`état ${badge}`}>
          {badge}
        </span>
      ) : null}
    </button>
  );
}
