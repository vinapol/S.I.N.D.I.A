import { useCallback, useEffect, useState } from "react";
import {
  fetchAuthStatus,
  fetchMe,
  logout as apiLogout,
  type AuthUser,
} from "../api/auth";
import { onAuthRequired } from "../lib/httpAuth";

type State =
  | { status: "loading" }
  | { status: "login"; defaultUser: string }
  | { status: "ready"; user: AuthUser; authDisabled?: boolean };

export function useAuth() {
  const [state, setState] = useState<State>({ status: "loading" });

  const check = useCallback(async () => {
    try {
      const st = await fetchAuthStatus();
      if (!st.enabled) {
        setState({
          status: "ready",
          user: { user_id: "moise", display_name: "moise" },
          authDisabled: true,
        });
        return;
      }
      try {
        const me = await fetchMe();
        if (me.auth_disabled) {
          setState({
            status: "ready",
            user: { user_id: "moise" },
            authDisabled: true,
          });
          return;
        }
        setState({
          status: "ready",
          user: {
            user_id: me.user_id,
            display_name: me.display_name,
          },
        });
      } catch {
        setState({
          status: "login",
          defaultUser: st.bootstrap_user || "moise",
        });
      }
    } catch {
      // Backend down / 502 — proposer login quand même (ou retry)
      setState({ status: "login", defaultUser: "moise" });
    }
  }, []);

  useEffect(() => {
    void check();
  }, [check]);

  useEffect(() => {
    return onAuthRequired(() => {
      setState({ status: "login", defaultUser: "moise" });
    });
  }, []);

  const onLoginSuccess = useCallback((userId: string) => {
    setState({
      status: "ready",
      user: { user_id: userId, display_name: userId },
    });
  }, []);

  const logout = useCallback(async () => {
    await apiLogout();
    setState({ status: "login", defaultUser: "moise" });
  }, []);

  return { state, onLoginSuccess, logout, reload: check };
}
