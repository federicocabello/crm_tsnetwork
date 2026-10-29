import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { jwtDecode } from "jwt-decode";
import type { AuthUser, LoginResponse } from "../types/auth";
import { AUTH_EXPIRED_EVENT, SESSION_EXPIRED_KEY, ApiError, api, clearToken, expireSession, getToken, setToken } from "../lib/api";
import { watchSession } from "./watchSession";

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

    if (!Number.isFinite(payload.exp) || !payload.exp || payload.exp <= now) {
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

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const cerrarSesionExpirada = () => {
      setUser(null);
      setIsLoading(false);
    };
    window.addEventListener(AUTH_EXPIRED_EVENT, cerrarSesionExpirada);
    const token = getToken();
    const stopWatching = watchSession(() => {
      const current = getToken();
      if (!current || !getUserFromToken(current)) {
        expireSession();
      } else {
        setUser(getUserFromToken(current));
      }
    });
    // Permite que se instalen las suscripciones antes de validar el estado inicial.
    const initialTimer = window.setTimeout(async () => {
      if (!active) return;
      if (!token) {
        setIsLoading(false);
        return;
      }
      const initialUser = getUserFromToken(token);
      if (!initialUser) {
        expireSession();
        return;
      }
      setUser(initialUser);
      setIsLoading(false);
      try {
        const result = await api<{ user: AuthUser }>("/api/me");
        if (active && getToken() === token && getUserFromToken(token)) setUser(result.user);
      } catch (error) {
        if (!active || getToken() !== token) return;
        if (error instanceof ApiError && (error.status === 401 || error.status === 403)) expireSession();
        else console.error("No se pudo validar la sesión:", error);
      }
    }, 0);
    return () => {
      active = false;
      window.clearTimeout(initialTimer);
      stopWatching();
      window.removeEventListener(AUTH_EXPIRED_EVENT, cerrarSesionExpirada);
    };
  }, []);

  async function login(u: string, p: string) {
    const data = await api<LoginResponse>("/api/login", {
      method: "POST",
      body: JSON.stringify({ user: u, password: p }),
      headers: { "Content-Type": "application/json" },
    });

    setToken(data.access_token);
    sessionStorage.removeItem(SESSION_EXPIRED_KEY);
    setUser(data.user);
  }

  function logout() {
    clearToken();
    sessionStorage.removeItem(SESSION_EXPIRED_KEY);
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
