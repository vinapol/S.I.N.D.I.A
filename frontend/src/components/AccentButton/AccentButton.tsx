import type { ButtonHTMLAttributes, ReactNode } from "react";
import "./AccentButton.css";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  children: ReactNode;
};

export function AccentButton({
  className,
  children,
  type = "button",
  ...rest
}: Props) {
  return (
    <button
      type={type}
      className={["accent-btn", className || ""].filter(Boolean).join(" ")}
      {...rest}
    >
      {children}
    </button>
  );
}
