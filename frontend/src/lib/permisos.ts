import { useCallback } from "react";
import { useAuth } from "../auth/AuthContext";

/** Permisos del usuario actual. Se cargan una vez por sesión en AuthProvider. */
export function usePermisos(): { puede: (clave: string) => boolean; cargando: boolean } {
  const { permisos, permisosCargando } = useAuth();
  const puede = useCallback((clave: string) => permisos?.[clave] === true, [permisos]);
  return { puede, cargando: permisosCargando };
}

export const fechaKey = (fecha: Date) =>
  `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(2, "0")}-${String(fecha.getDate()).padStart(2, "0")}`;

function sumarDias(key: string, dias: number): string {
  const [y, m, d] = key.split("-").map(Number);
  const fecha = new Date(y, m - 1, d);
  fecha.setDate(fecha.getDate() + dias);
  return fechaKey(fecha);
}

export type GruposFecha<T> = {
  atrasadas: T[];
  hoy: T[];
  manana: T[];
  proximas: T[];
  sinFecha: T[];
};

/** Agrupa por fecha "YYYY-MM-DD" respecto a `hoy` (mismo formato). Conserva el orden de entrada. */
export function agruparPorFecha<T>(items: T[], fecha: (t: T) => string | null, hoy: string): GruposFecha<T> {
  const manana = sumarDias(hoy, 1);
  const grupos: GruposFecha<T> = { atrasadas: [], hoy: [], manana: [], proximas: [], sinFecha: [] };
  for (const item of items) {
    const f = fecha(item);
    if (!f) grupos.sinFecha.push(item);
    else if (f < hoy) grupos.atrasadas.push(item);
    else if (f === hoy) grupos.hoy.push(item);
    else if (f === manana) grupos.manana.push(item);
    else grupos.proximas.push(item);
  }
  return grupos;
}
