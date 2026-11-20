import type { ReactNode } from "react";
import "./Layout.css";

type Props = {
  sidebarOpen: boolean;
  children: ReactNode;
};

export function Layout({ sidebarOpen, children }: Props) {
  return (
    <div className={`layout ${sidebarOpen ? "with-side" : "side-collapsed"}`}>
      {children}
    </div>
  );
}
