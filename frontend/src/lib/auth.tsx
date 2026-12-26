"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { api, ApiError, tokens, type Me } from "./api";

type AuthState = { me: Me | null; loading: boolean; error: string | null; logout: () => void; leaveIdle: () => void; reload: () => void };

const AuthContext = createContext<AuthState>({
  me: null,
  loading: true,
  error: null,
  logout: () => {},
  leaveIdle: () => {},
  reload: () => {},
});

/** Loads the signed-in user (role, level, scope, menu) and sends visitors without a login to /login. */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!tokens.access) {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    try {
      const data = await api<Me>("/api/auth/me/");
      setMe(data);
      setError(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        tokens.clear();
        router.replace("/login");
        return;
      }
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [router, pathname]);

  useEffect(() => {
    // Load once when the app opens; the timer keeps the state update out of the effect body.
    const t = setTimeout(load, 0);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const leave = useCallback((to: string) => {
    tokens.clear();
    setMe(null);
    router.replace(to);
  }, [router]);
  const logout = useCallback(() => leave("/login"), [leave]);
  const leaveIdle = useCallback(() => leave(`/login?idle=1&next=${encodeURIComponent(window.location.pathname)}`), [leave]);

  return <AuthContext.Provider value={{ me, loading, error, logout, leaveIdle, reload: load }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
