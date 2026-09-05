import { createContext, useContext, useState } from "react";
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

  return <AuthCtx.Provider value={{ session, login, logout }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
