import { Component, type ReactNode } from "react";
import { ConfirmDialog } from "./components/ConfirmDialog/ConfirmDialog";
import { IdeApprovalModal } from "./components/IdeApprovalModal/IdeApprovalModal";
import { MondeProposalModal } from "./components/MondeProposalModal/MondeProposalModal";
import { LoginScreen } from "./components/LoginScreen/LoginScreen";
import { useAppController } from "./hooks/useAppController";
import { useAuth } from "./hooks/useAuth";
import { SindiaApp } from "./shell/SindiaApp";

class ShellBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed) return null;
    return this.props.children;
  }
}

function AuthenticatedApp({
  userId,
  onLogout,
}: {
  userId: string;
  onLogout: () => void;
}) {
  const a = useAppController();
  return (
    <>
      <ShellBoundary>
        <SindiaApp a={a} onLogout={onLogout} />
      </ShellBoundary>
      <MondeProposalModal userId={userId} />
      <IdeApprovalModal userId={userId} />
      {a.actions.pending ? (
        <ConfirmDialog
          title={
            a.actions.pending.kind === "session"
              ? "Supprimer cette conversation ?"
              : "Supprimer ce document ?"
          }
          message="Cette action est définitive."
          confirmLabel="Supprimer"
          onConfirm={() => void a.actions.confirmPending()}
          onCancel={a.actions.cancelPending}
        />
      ) : null}
    </>
  );
}

export default function App() {
  const auth = useAuth();

  if (auth.state.status === "loading") {
    return (
      <div className="login-screen">
        <p className="login-hint">Chargement…</p>
      </div>
    );
  }

  if (auth.state.status === "login") {
    return (
      <LoginScreen
        defaultUser={auth.state.defaultUser}
        onSuccess={auth.onLoginSuccess}
      />
    );
  }

  return (
    <AuthenticatedApp
      userId={auth.state.user.user_id}
      onLogout={() => void auth.logout()}
    />
  );
}
