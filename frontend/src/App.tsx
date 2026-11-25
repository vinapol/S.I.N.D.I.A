import { ConfirmDialog } from "./components/ConfirmDialog/ConfirmDialog";
import { useAppController } from "./hooks/useAppController";
import { SindiaApp } from "./shell/SindiaApp";

export default function App() {
  const a = useAppController();
  return (
    <>
      <SindiaApp a={a} />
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
