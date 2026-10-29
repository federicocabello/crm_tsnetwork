import { jwtDecode } from "jwt-decode";
import { getToken } from "../lib/api";

// Los temporizadores pueden pausarse al suspender el equipo o una pestaña.
export function watchSession(onInvalidOrChanged: () => void) {
  let previous = getToken();
  let timer: number;
  function check() {
    const token = getToken();
    let expires = 0;
    try {
      expires = token ? Number(jwtDecode<{ exp?: number }>(token).exp) * 1000 : 0;
    } catch { /* Un token ilegible requiere volver a iniciar sesión. */ }
    if (token !== previous || (token && (!Number.isFinite(expires) || expires <= Date.now()))) {
      previous = token;
      onInvalidOrChanged();
      previous = getToken();
    }
    window.clearTimeout(timer);
    const remaining = expires - Date.now();
    timer = window.setTimeout(check, remaining > 0 ? Math.min(remaining, 15000) : 15000);
  }
  timer = window.setTimeout(check, 0);
  window.addEventListener("focus", check);
  window.addEventListener("pageshow", check);
  window.addEventListener("storage", check);
  document.addEventListener("visibilitychange", check);
  return () => {
    window.clearTimeout(timer);
    window.removeEventListener("focus", check);
    window.removeEventListener("pageshow", check);
    window.removeEventListener("storage", check);
    document.removeEventListener("visibilitychange", check);
  };
}
