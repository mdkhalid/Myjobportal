import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useQuery } from "@tanstack/react-query";

import { api, clearTokens, getAccessToken, type TokenPairOut, type UserOut } from "../lib/api";

interface AuthContextValue {
  user: UserOut | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<TokenPairOut>;
  signup: (email: string, password: string, fullName: string) => Promise<TokenPairOut>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [hasToken, setHasToken] = useState(() => Boolean(getAccessToken()));

  const meQuery = useQuery({
    queryKey: ["me"],
    queryFn: () => api.me(),
    enabled: hasToken,
    retry: false,
  });

  useEffect(() => {
    if (meQuery.isError) setHasToken(false);
  }, [meQuery.isError]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user: meQuery.data ?? null,
      isAuthenticated: Boolean(meQuery.data),
      isLoading: hasToken && meQuery.isLoading,
      login: async (email, password) => {
        const result = await api.login(email, password);
        setHasToken(true);
        return result;
      },
      signup: async (email, password, fullName) => {
        const result = await api.signup(email, password, fullName);
        setHasToken(true);
        return result;
      },
      logout: () => {
        api.logout();
        clearTokens();
        setHasToken(false);
      },
    }),
    [hasToken, meQuery.data, meQuery.isLoading],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
