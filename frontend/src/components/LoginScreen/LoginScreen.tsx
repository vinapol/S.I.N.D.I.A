import { useState, type FormEvent } from "react";
import { login } from "../../api/auth";
import "./LoginScreen.css";
import { DEFAULT_USER_ID } from "../../lib/identity";

type Props = {
  defaultUser?: string;
  onSuccess: (userId: string) => void;
};

export function LoginScreen({ defaultUser = DEFAULT_USER_ID, onSuccess }: Props) {
  const [userId, setUserId] = useState(defaultUser);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const res = await login(userId.trim(), password);
      if (!res.ok) {
        setError(typeof res.error === "string" ? res.error : "identifiants invalides");
        return;
      }
      onSuccess(res.user_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "échec connexion");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login-screen">
      <div className="login-card">
        <div className="login-brand">
          <span className="logo-mark" aria-hidden="true" />
          <div>
            <strong>S.I.N.D.I.A.</strong>
            <em>Connexion</em>
          </div>
        </div>
        <p className="login-hint">
          Accès protégé — nécessaire hors localhost et sur le réseau.
        </p>
        <form className="login-form" onSubmit={(e) => void onSubmit(e)}>
          <label>
            Identifiant
            <input
              autoComplete="username"
              value={userId}
              onChange={(e) => setUserId(e.target.value)}
              required
            />
          </label>
          <label>
            Mot de passe
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={8}
            />
          </label>
          {error ? <p className="login-error">{error}</p> : null}
          <button type="submit" disabled={busy || password.length < 8}>
            {busy ? "…" : "Entrer"}
          </button>
        </form>
      </div>
    </div>
  );
}
