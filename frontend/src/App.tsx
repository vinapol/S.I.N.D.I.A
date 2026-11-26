import { ConfirmDialog } from "./components/ConfirmDialog/ConfirmDialog";
import { LoginScreen } from "./components/LoginScreen/LoginScreen";
import { useAppController } from "./hooks/useAppController";
import { useAuth } from "./hooks/useAuth";
import { SindiaApp } from "./shell/SindiaApp";

function AuthenticatedApp({ onLogout }: { onLogout: () => void }) {
  const a = useAppController();
  return (
    <>
      <SindiaApp a={a} onLogout={onLogout} />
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

  return <AuthenticatedApp onLogout={() => void auth.logout()} />;
}
