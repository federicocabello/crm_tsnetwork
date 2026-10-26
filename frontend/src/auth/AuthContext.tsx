import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { jwtDecode } from "jwt-decode";
import type { AuthUser, LoginResponse } from "../types/auth";
import { AUTH_EXPIRED_EVENT, ApiError, api, clearToken, getToken, setToken } from "../lib/api";

type AuthState = {
  user: AuthUser | null;
  isLoading: boolean;
  login: (user: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthState | null>(null);

type TokenPayload = {
  exp?: number;
  user?: AuthUser;
  sub?: string | AuthUser;
};

function getUserFromToken(token: string): AuthUser | null {
  try {
    const payload = jwtDecode<TokenPayload>(token);
    const now = Math.floor(Date.now() / 1000);

    if (payload.exp && payload.exp <= now) {
      return null;
    }

    if (payload.user) {
      return payload.user;
    }

    if (payload.sub && typeof payload.sub === "object") {
      return payload.sub;
    }

    return null;
  } catch (error) {
    console.error("Token invalido:", error);
    return null;
  }
}

function getTokenExpirationMs(token: string): number | null {
  try {
    const payload = jwtDecode<TokenPayload>(token);
    return payload.exp ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    const token = getToken();

    if (!token) {
      setIsLoading(false);
      return; // ⚠ No hay token → no hacemos fetch
    }

    // Si hay token, validamos la sesión
    const userFromToken = getUserFromToken(token);
    if (!userFromToken) {
      clearToken();
      setUser(null);
      setIsLoading(false);
      return;
    }

    setUser(userFromToken);

    api<{ user: AuthUser }>("/api/me")
      .then((d) => setUser(d.user))
      .catch((e) => {
        if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
          clearToken();
          setUser(null);
        } else {
          console.error("Fallo /api/me (NO cierro sesión):", e);
        }
      })
      .finally(() => setIsLoading(false));
  }, []);

  useEffect(() => {
    const cerrarSesionExpirada = () => {
      clearToken();
      setUser(null);
    };

    window.addEventListener(AUTH_EXPIRED_EVENT, cerrarSesionExpirada);
    return () => window.removeEventListener(AUTH_EXPIRED_EVENT, cerrarSesionExpirada);
  }, []);

  useEffect(() => {
    if (!user) return;

    const token = getToken();
    const expiraEn = token ? getTokenExpirationMs(token) : null;
    const espera = expiraEn ? Math.max(expiraEn - Date.now(), 0) : 0;

    const timer = window.setTimeout(() => {
      clearToken();
      setUser(null);
    }, espera);

    return () => window.clearTimeout(timer);
  }, [user]);

  async function login(u: string, p: string) {
    const data = await api<LoginResponse>("/api/login", {
      method: "POST",
      body: JSON.stringify({ user: u, password: p }),
      headers: { "Content-Type": "application/json" },
    });

    setToken(data.access_token);
    setUser(data.user);
  }

  function logout() {
    clearToken();
    setUser(null);
  }

  const value = useMemo(() => ({ user, isLoading, login, logout }), [user, isLoading]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth debe usarse dentro de <AuthProvider>");
  return ctx;
}
