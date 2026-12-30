import { createContext, useContext, useEffect, useState } from "react";
import { syncPrefs, clearPrefs } from "./prefs";
import { api, getSession, saveSession, clearSession } from "./api";

const SESSION_KEY = "hp_session";
// Call after saving a name (or anything else the top bar shows): the top bar asks the server again.
export function refreshMe() { window.dispatchEvent(new Event("cmb-me")); }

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
  // The name and ID in the top bar come from the server each time the app opens and after
  // any save that changes them, not only from the copy kept since sign-in.
  useEffect(() => {
    if (!uid) return undefined;
    let live = true;
    const load = async () => {
      try {
        const me = await api.get("/auth/me");
        const cur = getSession();
        if (!live || !cur || cur.user_id !== me.user_id) return;
        const next = { ...cur, name: me.name ?? cur.name, healthpass_id: me.healthpass_id ?? cur.healthpass_id };
        if (next.name !== cur.name || next.healthpass_id !== cur.healthpass_id) {
          localStorage.setItem(SESSION_KEY, JSON.stringify(next));
          setSession(next);
        }
      } catch { /* offline: keep what we have */ }
    };
    load();
    window.addEventListener("cmb-me", load);
    return () => { live = false; window.removeEventListener("cmb-me", load); };
  }, [uid]);

  return <AuthCtx.Provider value={{ session, login, logout }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
