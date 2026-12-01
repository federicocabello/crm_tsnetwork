import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ClipboardCheck } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { api } from "../lib/api";
import { usePermisos } from "../lib/permisos";
import type { Prioridad, Tarea } from "../types/tareas";

const COLOR_PRIORIDAD: Record<Prioridad, { fondo: string; texto: string }> = {
  alta: { fondo: "bg-red-500", texto: "Prioridad alta" },
  normal: { fondo: "bg-gray-400", texto: "Prioridad normal" },
  baja: { fondo: "bg-blue-500", texto: "Prioridad baja" },
};

const abierta = (t: Tarea) => t.estado === "pendiente" || t.estado === "en_curso";

/** Tareas abiertas con fecha límite en `dia` ("YYYY-MM-DD"). Sin tareas o ante cualquier error, no pinta nada. */
export default function TareasDelDia({ dia }: { dia: string }) {
  const { puede, cargando } = usePermisos();
  const acceso = puede("tareas.acceso");
  const { user } = useAuth();
  const uid = user ? Number(user.id) : null;
  const editable = (t: Tarea) =>
    puede("tareas.editar_todas") || (uid !== null && (t.asignado === uid || t.creador === uid));
  const [tareas, setTareas] = useState<Tarea[]>([]);
  const [ocupada, setOcupada] = useState<number | null>(null);
  const [errorId, setErrorId] = useState<number | null>(null);
  const seq = useRef(0);

  const cargar = useCallback(async () => {
    const mio = ++seq.current;
    try {
      let lista: Tarea[];
      if (acceso) {
        const d = await api<{ tareas: Tarea[] }>(`/api/tareas?desde=${dia}&hasta=${dia}&estado=abiertas`);
        lista = d.tareas ?? [];
      } else {
        const d = await api<{ tareas: Tarea[] }>("/api/mis-tareas");
        lista = d.tareas ?? [];
      }
      if (mio !== seq.current) return;
      setTareas(lista.filter((t) => t.fecha_limite === dia && abierta(t)));
    } catch {
      if (mio !== seq.current) return;
      setTareas([]);
    }
  }, [acceso, dia]);

  useEffect(() => {
    if (cargando) return;
    void cargar();
  }, [cargando, cargar]);

  async function marcarHecha(t: Tarea) {
    setOcupada(t.id);
    setErrorId(null);
    try {
      await api(`/api/tareas/${t.id}`, { method: "PATCH", body: JSON.stringify({ estado: "hecha" }) });
      await cargar();
    } catch {
      setErrorId(t.id); // la tarea sigue en la lista; se avisa en su tarjeta
    } finally {
      setOcupada(null);
    }
  }

  if (cargando || tareas.length === 0) return null;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2 px-1 pb-1">
        <div className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-blue-600 text-white shadow-sm">
            <ClipboardCheck className="h-3.5 w-3.5" />
          </span>
          <span className="text-xs font-black uppercase tracking-wider text-[var(--text-primary)]">
            Tareas del día ({tareas.length})
          </span>
        </div>
        {acceso && (
          <Link to="/tareas" className="text-xs font-bold text-blue-600 hover:underline dark:text-blue-400">
            Ver todas
          </Link>
        )}
      </div>
      {tareas.map((t) => (
        <div
          key={t.id}
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 shadow-sm"
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <span
              className={`h-2.5 w-2.5 shrink-0 rounded-full ${COLOR_PRIORIDAD[t.prioridad].fondo}`}
              title={COLOR_PRIORIDAD[t.prioridad].texto}
              aria-label={COLOR_PRIORIDAD[t.prioridad].texto}
            />
            <div className="min-w-0">
              <div className="truncate text-sm font-extrabold text-[var(--text-primary)]">
                {t.hora ? `${t.hora} · ` : ""}
                {t.titulo}
              </div>
              {t.asignado_nombre && (
                <div className="truncate text-xs text-[var(--text-secondary)]">{t.asignado_nombre}</div>
              )}
            </div>
          </div>
          {editable(t) && (
            <button
              type="button"
              disabled={ocupada === t.id}
              onClick={() => void marcarHecha(t)}
              className="shrink-0 rounded-lg bg-green-600 px-3 py-1 text-xs font-bold text-white hover:bg-green-700 disabled:opacity-50"
            >
              Hecha
            </button>
          )}
          {errorId === t.id && (
            <div role="alert" className="basis-full text-xs font-semibold text-red-500">
              No se pudo marcar como hecha. Intente de nuevo.
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
