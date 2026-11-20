import type { ButtonHTMLAttributes, ReactNode } from "react";
import "./GhostButton.css";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  danger?: boolean;
  children: ReactNode;
};

export function GhostButton({ danger, className, children, ...rest }: Props) {
  const cls = ["ghost-btn", danger ? "danger" : "", className || ""]
    .filter(Boolean)
    .join(" ");
  return (
    <button type="button" className={cls} {...rest}>
      {children}
    </button>
  );
}
