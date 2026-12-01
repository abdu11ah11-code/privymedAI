// Session state for the server build: who is signed in, their institute and policy.
// The CSRF token lives in memory only (api.setCsrf). The static build has no accounts.
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { type Me, getMe, logout, setCsrf } from "./api";
import { IS_STATIC } from "./backend";

interface AuthState {
  me: Me | null;
  loading: boolean;
  notice: string | null;
  signedIn: (m: Me) => Promise<boolean>;
  signOut: () => Promise<string | null>;
  expire: (message: string) => void;
  setMe: (m: Me) => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMeState] = useState<Me | null>(null);
  const [loading, setLoading] = useState(!IS_STATIC);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    if (IS_STATIC) return;
    getMe()
      .then((m) => {
        setMeState(m);
        setCsrf(m.csrf);
      })
      .catch(() => undefined) // 401: not signed in
      .finally(() => setLoading(false));
  }, []);

  const expire = useCallback((message: string) => {
    setMeState(null);
    setCsrf(null);
    setNotice(message);
  }, []);

  /** Confirms the browser kept the session cookie (review P001-M4) before trusting it. */
  const signedIn = useCallback(
    async (m: Me) => {
      setCsrf(m.csrf);
      try {
        const confirmed = await getMe();
        setMeState(confirmed);
        setCsrf(confirmed.csrf);
        setNotice(null);
        return true;
      } catch {
        expire("Your browser did not keep the sign-in cookie. Open the app directly (not embedded in another page) and allow cookies for this site.");
        return false;
      }
    },
    [expire],
  );

  const signOut = useCallback(async () => {
    try {
      await logout();
    } catch (e) {
      return `Sign-out failed: ${(e as Error).message}. You are still signed in.`;
    }
    setMeState(null);
    setCsrf(null);
    return null;
  }, []);

  // A password change returns a fresh session, so the CSRF token travels with Me.
  const setMe = useCallback((m: Me) => {
    setMeState(m);
    setCsrf(m.csrf);
  }, []);

  return (
    <AuthContext.Provider value={{ me, loading, notice, signedIn, signOut, expire, setMe }}>{children}</AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
