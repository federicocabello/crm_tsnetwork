const TOKEN_KEY = "tsnetwork_access_token";
export const AUTH_EXPIRED_EVENT = "tsnetwork:auth-expired";
export const SESSION_EXPIRED_KEY = "tsnetwork_session_expired";

export function expireSession() {
  clearToken();
  sessionStorage.setItem(SESSION_EXPIRED_KEY, "1");
  window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
}

// =======================
// Token helpers
// =======================
export function setToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

// =======================
// Error custom
// =======================
export class ApiError extends Error {
  status: number;
  payload: unknown;

  constructor(status: number, payload: unknown) {
    const message =
      typeof payload === "object" && payload !== null && "error" in payload
        ? String((payload as { error: unknown }).error)
        : `HTTP ${status}`;
    super(message);
    this.status = status;
    this.payload = payload;
  }
}



// Usar para JSON, archivos y PDFs. No fija Content-Type: FormData necesita su boundary.
export async function authFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const url = new URL(path, window.location.origin);
  const backend = new URL(import.meta.env.VITE_API_BASE_URL || window.location.origin, window.location.origin);
  const esApi = (url.origin === window.location.origin || url.origin === backend.origin)
    && url.pathname.startsWith("/api/");
  if (!esApi) return fetch(path, options);
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  else headers.delete("Authorization");
  const response = await fetch(path, { ...options, headers });
  // Una respuesta tardía de la sesión anterior no debe cerrar una sesión nueva.
  if (response.status === 401 && token && getToken() === token) {
    expireSession();
  }
  return response;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  // Siempre usar rutas relativas para que el proxy de Vite maneje CORS
  // Las URLs absolutas bypassean el proxy y causan errores CORS
  const url = path.startsWith("/") ? path : `/${path}`;

  const res = await authFetch(url, {
    ...options,
    headers,
  });

  const text = await res.text().catch(() => "");
  let payload: unknown = null;

  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = text;
  }

  if (!res.ok) {
    throw new ApiError(res.status, payload);
  }

  return payload as T;
}
