import { createContext, useContext, useEffect, useState } from "react";
import { syncPrefs, clearPrefs } from "./prefs";
import { getSession, saveSession, clearSession } from "./api";

const AuthCtx = createContext(null);

export function AuthProvider({ children }) {
  const [session, setSession] = useState(getSession());

  const login = (data) => {
    saveSession(data);
    setSession(getSession());
  };
  const logout = () => {
    clearSession();
    setSession(null);
  };
  // Load this person's saved language and settings whenever someone signs in.
  const uid = session?.user_id;
  useEffect(() => { if (uid) syncPrefs(uid); else clearPrefs(); }, [uid]);

  return <AuthCtx.Provider value={{ session, login, logout }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
