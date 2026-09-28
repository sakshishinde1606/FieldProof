import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { getCurrentUser, login as requestLogin, type User } from "./api";

const TOKEN_KEY = "fieldproof.access_token";
type AuthContextValue = { token: string | null; user: User | null; isLoading: boolean; signIn: (email: string, password: string) => Promise<void>; signOut: () => void };
const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(Boolean(token));

  useEffect(() => {
    if (!token) { setUser(null); setIsLoading(false); return; }
    setIsLoading(true);
    getCurrentUser(token).then(setUser).catch(() => { localStorage.removeItem(TOKEN_KEY); setToken(null); setUser(null); }).finally(() => setIsLoading(false));
  }, [token]);

  const value = useMemo<AuthContextValue>(() => ({
    token, user, isLoading,
    signIn: async (email, password) => { const response = await requestLogin(email, password); localStorage.setItem(TOKEN_KEY, response.access_token); setToken(response.access_token); },
    signOut: () => { localStorage.removeItem(TOKEN_KEY); setToken(null); setUser(null); },
  }), [isLoading, token, user]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
