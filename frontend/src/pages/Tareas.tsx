import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { CalendarDays, Plus, Repeat2, Search, X } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { api } from "../lib/api";
import { agruparPorFecha, fechaKey, usePermisos } from "../lib/permisos";
import Loading from "../components/Loading";
import ModalConfirm from "../components/ModalConfirm";
import NuevaTareaModal from "../components/NuevaTareaModal";
import type { Asignable, EstadoTarea, Prioridad, Tarea } from "../types/tareas";

type FiltroEstado = "abiertas" | "todas" | EstadoTarea;

const COLOR_PRIORIDAD: Record<Prioridad, { fondo: string; texto: string }> = {
  alta: { fondo: "bg-red-500", texto: "Prioridad alta" },
  normal: { fondo: "bg-gray-400", texto: "Prioridad normal" },
  baja: { fondo: "bg-blue-500", texto: "Prioridad baja" },
};

const ETIQUETA_ESTADO: Record<EstadoTarea, string> = {
  pendiente: "Pendiente",
  en_curso: "En curso",
  hecha: "Hecha",
  cancelada: "Cancelada",
};

function fechaCorta(f: string | null, hora: string | null) {
  if (!f) return "";
  const [, m, d] = f.split("-");
  return `${d}/${m}${hora ? ` ${hora}` : ""}`;
}

/** Siguiente paso del botón principal de cada fila. */
function accion(t: Tarea): { texto: string; estado: EstadoTarea } {
  if (t.estado === "pendiente") return { texto: "Empezar", estado: "en_curso" };
  if (t.estado === "en_curso") return { texto: "Hecha", estado: "hecha" };
  return { texto: "Reabrir", estado: "pendiente" };
}

export default function Tareas() {
  const { puede, cargando } = usePermisos();
  const { user } = useAuth();
  // Misma lista que la ruta /tareas-programadas en main.tsx
  const veProgramadas = !!user && ["usuario", "moderador", "administrador", "superadmin"].includes(user.rol);
  const [tareas, setTareas] = useState<Tarea[]>([]);
  const [personas, setPersonas] = useState<Asignable[]>([]);
  const [persona, setPersona] = useState("");
  const [estado, setEstado] = useState<FiltroEstado>("abiertas");
  const [buscar, setBuscar] = useState("");
  const [q, setQ] = useState("");
  const [cargandoLista, setCargandoLista] = useState(true);
  const [error, setError] = useState("");
  const [errorPersonas, setErrorPersonas] = useState("");
  const [ocupada, setOcupada] = useState<number | null>(null);
  const [nueva, setNueva] = useState(false);
  const [porCancelar, setPorCancelar] = useState<Tarea | null>(null);

  const seq = useRef(0);
  const acceso = puede("tareas.acceso");

  // Espera breve al escribir en el buscador.
  useEffect(() => {
    const t = window.setTimeout(() => setQ(buscar.trim()), 300);
    return () => window.clearTimeout(t);
  }, [buscar]);

  useEffect(() => {
    if (!acceso) return;
    api<{ usuarios: Asignable[] }>("/api/tareas/asignables")
      .then((d) => setPersonas(d.usuarios ?? []))
      .catch((err) => {
        setPersonas([]);
        setErrorPersonas(err instanceof Error ? err.message : "No se pudo cargar la lista de personas");
      });
  }, [acceso]);

  const cargar = useCallback(async () => {
    const params = new URLSearchParams({ estado });
    if (persona) params.set("asignado", persona);
    if (q) params.set("q", q);
    const mio = ++seq.current;
    try {
      const d = await api<{ tareas: Tarea[] }>(`/api/tareas?${params.toString()}`);
      if (mio !== seq.current) return;
      setTareas(d.tareas ?? []);
      setError("");
    } catch (err) {
      if (mio !== seq.current) return;
      setError(err instanceof Error ? err.message : "No se pudieron cargar las tareas");
    } finally {
      if (mio === seq.current) setCargandoLista(false);
    }
  }, [estado, persona, q]);

  useEffect(() => {
    if (!acceso) return;
    setCargandoLista(true);
    void cargar();
  }, [acceso, cargar]);

  const cambiarEstado = async (t: Tarea, nuevo: EstadoTarea) => {
    setOcupada(t.id);
    setError("");
    try {
      await api<{ tarea: Tarea }>(`/api/tareas/${t.id}`, { method: "PATCH", body: JSON.stringify({ estado: nuevo }) });
      await cargar();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo actualizar la tarea");
    } finally {
      setOcupada(null);
    }
  };

  const grupos = useMemo(() => {
    const cerradas = tareas.filter((t) => t.estado === "hecha" || t.estado === "cancelada");
    const abiertas = tareas.filter((t) => t.estado !== "hecha" && t.estado !== "cancelada");
    const g = agruparPorFecha(abiertas, (t) => t.fecha_limite, fechaKey(new Date()));
    return [
      { clave: "atrasadas", titulo: "Atrasadas", items: g.atrasadas, alerta: true },
      { clave: "hoy", titulo: "Hoy", items: g.hoy, alerta: false },
      { clave: "proximas", titulo: "Próximos días", items: [...g.manana, ...g.proximas], alerta: false },
      { clave: "sin", titulo: "Sin fecha", items: g.sinFecha, alerta: false },
      { clave: "hechas", titulo: "Cerradas recientes", items: cerradas, alerta: false },
    ].filter((x) => x.items.length > 0);
  }, [tareas]);

  if (cargando) return <Loading />;

  if (!acceso) {
    return (
      <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] p-8 text-center text-[var(--text-3)]">
        No tienes acceso a esta pantalla.
      </div>
    );
  }

  return (
    <div className="h-full min-h-0 overflow-y-auto pr-4">
      <section className="space-y-4 pb-6">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl font-black">Tareas</h1>
          <div className="flex flex-wrap items-center gap-2">
            {veProgramadas && (
              <Link to="/tareas-programadas" className="btn-secondary">
                <CalendarDays className="h-4 w-4" />
                Calendario
              </Link>
            )}
            {veProgramadas && puede("tareas.plantillas") && (
              <Link to="/tareas-programadas" className="btn-secondary">
                <Repeat2 className="h-4 w-4" />
                Plantillas
              </Link>
            )}
            {puede("tareas.crear") && (
              <button type="button" onClick={() => setNueva(true)} className="btn-primary">
                <Plus className="h-4 w-4" />
                Nueva tarea
              </button>
            )}
          </div>
        </header>

        <div className="grid gap-2 sm:grid-cols-[180px_180px_1fr]">
          <select aria-label="Persona" value={persona} onChange={(e) => setPersona(e.target.value)}>
            <option value="">Persona: todos</option>
            {personas.map((p) => (
              <option key={p.id} value={p.id}>
                {p.fullname}
              </option>
            ))}
          </select>
          <select aria-label="Estado" value={estado} onChange={(e) => setEstado(e.target.value as FiltroEstado)}>
            <option value="abiertas">Abiertas</option>
            <option value="todas">Todas</option>
            <option value="pendiente">Pendientes</option>
            <option value="en_curso">En curso</option>
            <option value="hecha">Hechas</option>
            <option value="cancelada">Canceladas</option>
          </select>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-3)]" />
            <input
              aria-label="Buscar"
              value={buscar}
              onChange={(e) => setBuscar(e.target.value)}
              placeholder="Buscar…"
              className="w-full !pl-9"
            />
          </div>
        </div>

        {errorPersonas && (
          <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm font-semibold text-red-300">
            {errorPersonas}
          </div>
        )}
        {error && (
          <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm font-semibold text-red-300">
            {error}
          </div>
        )}

        {cargandoLista ? (
          <Loading />
        ) : grupos.length === 0 ? (
          <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] p-8 text-center text-[var(--text-3)]">
            No hay tareas con estos filtros.
          </div>
        ) : (
          grupos.map((g) => (
            <section key={g.clave} aria-label={g.titulo}>
              <h2 className={`mb-2 text-xs font-black uppercase tracking-wide ${g.alerta ? "text-red-400" : "text-[var(--text-3)]"}`}>
                {g.titulo} ({g.items.length})
              </h2>
              <div className="overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]">
                {g.items.map((t) => {
                  const a = accion(t);
                  const prio = COLOR_PRIORIDAD[t.prioridad];
                  const cerrada = t.estado === "hecha" || t.estado === "cancelada";
                  return (
                    <article key={t.id} className="flex items-center gap-3 border-b border-[var(--border)] px-4 py-3 last:border-0">
                      <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${prio.fondo}`} title={prio.texto} aria-label={prio.texto} />
                      <div className="min-w-0 flex-1">
                        <div className={`truncate font-bold ${cerrada ? "text-[var(--text-3)] line-through" : ""}`}>{t.titulo}</div>
                        <div className="mt-0.5 flex flex-wrap gap-x-2 text-xs text-[var(--text-3)]">
                          {t.cliente && <span>{t.cliente}</span>}
                          {t.asignado_nombre && <span>{t.asignado_nombre}</span>}
                          {t.fecha_limite && <span>{fechaCorta(t.fecha_limite, t.hora)}</span>}
                          {(t.estado === "en_curso" || t.estado === "cancelada") && <span>{ETIQUETA_ESTADO[t.estado]}</span>}
                        </div>
                      </div>
                      {(t.estado === "pendiente" || t.estado === "en_curso") && (
                        <button
                          type="button"
                          onClick={() => setPorCancelar(t)}
                          disabled={ocupada === t.id}
                          aria-label={`Cancelar ${t.titulo}`}
                          title="Cancelar tarea"
                          className="btn-icon">
                          <X className="h-4 w-4" />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void cambiarEstado(t, a.estado)}
                        disabled={ocupada === t.id}
                        className={a.estado === "pendiente" ? "btn-secondary" : "btn-primary"}>
                        {a.texto}
                      </button>
                    </article>
                  );
                })}
              </div>
            </section>
          ))
        )}
      </section>

      <NuevaTareaModal abierta={nueva} onCerrar={() => setNueva(false)} onCreada={() => void cargar()} />

      {porCancelar && (
        <ModalConfirm
          message="¿Cancelar esta tarea?"
          descripcion={`“${porCancelar.titulo}” quedará como cancelada. Podrás reabrirla después.`}
          onCancel={() => setPorCancelar(null)}
          onConfirm={() => {
            const t = porCancelar;
            setPorCancelar(null);
            void cambiarEstado(t, "cancelada");
          }}
        />
      )}
    </div>
  );
}
