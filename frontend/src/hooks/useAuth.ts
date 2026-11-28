import { useCallback, useEffect, useState } from "react";
import {
  fetchAuthStatus,
  fetchMe,
  logout as apiLogout,
  type AuthUser,
} from "../api/auth";
import { onAuthRequired } from "../lib/httpAuth";
import { DEFAULT_USER_ID } from "../lib/identity";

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
          user: { user_id: DEFAULT_USER_ID, display_name: DEFAULT_USER_ID },
          authDisabled: true,
        });
        return;
      }
      try {
        const me = await fetchMe();
        if (me.auth_disabled) {
          setState({
            status: "ready",
            user: { user_id: DEFAULT_USER_ID },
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
          defaultUser: st.bootstrap_user || DEFAULT_USER_ID,
        });
      }
    } catch {
      // Backend down / 502 — proposer login quand même (ou retry)
      setState({ status: "login", defaultUser: DEFAULT_USER_ID });
    }
  }, []);

  useEffect(() => {
    void check();
  }, [check]);

  useEffect(() => {
    return onAuthRequired(() => {
      setState({ status: "login", defaultUser: DEFAULT_USER_ID });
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
    setState({ status: "login", defaultUser: DEFAULT_USER_ID });
  }, []);

  return { state, onLoginSuccess, logout, reload: check };
}
