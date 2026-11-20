type Props = {
  icon: string;
  label: string;
  active?: boolean;
  onClick: () => void;
};

export function SidebarNavItem({ icon, label, active, onClick }: Props) {
  return (
    <button
      type="button"
      className={active ? "side-nav-item on" : "side-nav-item"}
      onClick={onClick}
    >
      <span className="side-nav-ico" aria-hidden>
        {icon}
      </span>
      {label}
    </button>
  );
}
