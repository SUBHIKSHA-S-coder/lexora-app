import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { setAccessToken, setSessionEndedHandler } from "../services/api";
import * as auth from "../services/authService";

const AuthContext = createContext(null);

/** Session state. On load the httpOnly refresh cookie is exchanged for an in-memory access token. */
export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const ended = useCallback(() => {
    setAccessToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setSessionEndedHandler(ended);
    auth.restoreSession().then((u) => setUser(u)).finally(() => setLoading(false));
  }, [ended]);

  const value = useMemo(() => ({
    user,
    loading,
    isAdmin: user?.role === "admin" || user?.role === "senior_admin",
    isReviewer: !!user && user.role !== "employee",
    isSenior: user?.role === "senior_admin",
    login: async (email, password, portal) => setUser(await auth.login(email, password, portal)),
    register: async (body) => setUser(await auth.register(body)),
    refreshUser: async () => setUser(await auth.me()),
    logout: async () => {
      await auth.logout();
      setUser(null);
    },
  }), [user, loading]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
