import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, Clock, Copy, MapPin, MessageCircle, Phone, Plus, UserRoundCheck } from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../auth/AuthContext";
import { agruparPorFecha, fechaKey, usePermisos } from "../lib/permisos";
import Loading from "../components/Loading";
import NuevaTareaModal from "../components/NuevaTareaModal";
import type { EstadoTarea, Tarea } from "../types/tareas";

type Cita = {
  idcita: number;
  nombre: string;
  dia: string;
  hora: string;
  hora_format: string;
  idagente: number;
  tipo: string;
  idestado: string;
  estado: string;
  color: string;
  telefono: string | null;
  direccion: string | null;
};

type Item =
  | { origen: "cita"; clave: string; fecha: string; hora: string; cita: Cita }
  | { origen: "tarea"; clave: string; fecha: string | null; hora: string; tarea: Tarea };

type SeccionKey = "hoy" | "manana" | "proximas" | "atrasadas" | "sinFecha" | "hechas";

const TAREAS_POR_PAGINA = 10;
const ETIQUETA_ESTADO: Record<EstadoTarea, string> = {
  pendiente: "Pendiente",
  en_curso: "En curso",
  hecha: "Hecha",
  cancelada: "Cancelada",
};
const BOTON_ACCION =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-4 text-sm font-black transition disabled:opacity-50";
const BOTON_CONTACTO =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-xl border border-[var(--bg-border)] bg-[var(--bg-surface-2)] px-4 text-sm font-bold text-[var(--text-primary)] hover:text-orange-500 transition";

function soloDigitos(v: string | null) {
  return (v || "").replace(/\D/g, "");
}

function fechaCorta(fecha: string) {
  const [year, month, day] = fecha.split("-").map(Number);
  return new Date(year, (month || 1) - 1, day || 1).toLocaleDateString("es-AR", {
    day: "2-digit",
    month: "2-digit",
  });
}

function tipoLabel(tipo: string) {
  const value = (tipo || "").toLowerCase();
  if (value.includes("soporte")) return "Soporte";
  if (value.includes("internet")) return "Internet";
  if (value.includes("instalacion") || value.includes("desdecero")) return "Instalación";
  return "Cámaras";
}

async function copiarAlPortapapeles(texto: string) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(texto);
    return;
  }

  const textarea = document.createElement("textarea");
  textarea.value = texto;
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  const copiado = document.execCommand("copy");
  textarea.remove();
  if (!copiado) throw new Error("No se pudo copiar la lista");
}

function datosItem(i: Item) {
  if (i.origen === "cita") {
    return {
      titulo: i.cita.nombre,
      telefono: i.cita.telefono,
      direccion: i.cita.direccion,
      horaTexto: i.cita.hora_format || i.cita.hora || "Sin hora",
      estado: i.cita.estado,
      detalle: tipoLabel(i.cita.tipo),
    };
  }
  const t = i.tarea;
  return {
    titulo: t.titulo,
    telefono: t.telefono,
    direccion: t.direccion,
    horaTexto: t.hora || "Sin hora",
    estado: ETIQUETA_ESTADO[t.estado],
    detalle: t.cliente || "",
  };
}

export default function MisTareasTecnico() {
  const { user } = useAuth();
  const { puede, cargando: permisosCargando } = usePermisos();
  const navigate = useNavigate();
  const [tareas, setTareas] = useState<Tarea[]>([]);
  const [citas, setCitas] = useState<Cita[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [ocupada, setOcupada] = useState<number | null>(null);
  const [nueva, setNueva] = useState(false);
  const [seccionesCerradas, setSeccionesCerradas] = useState<Set<string>>(() => new Set());
  const [paginas, setPaginas] = useState<Record<SeccionKey, number>>({
    hoy: 1,
    manana: 1,
    proximas: 1,
    atrasadas: 1,
    sinFecha: 1,
    hechas: 1,
  });
  const [estadoCopia, setEstadoCopia] = useState<"idle" | "copiado" | "error">("idle");
  const seq = useRef(0);

  const cargar = useCallback(async () => {
    const mio = ++seq.current;
    try {
      const d = await api<{ tareas: Tarea[]; citas: Cita[] }>("/api/mis-tareas");
      if (mio !== seq.current) return;
      setTareas(d.tareas ?? []);
      setCitas(d.citas ?? []);
      setError("");
    } catch (err) {
      if (mio !== seq.current) return;
      setError(err instanceof Error ? err.message : "No se pudieron cargar las tareas");
    } finally {
      if (mio === seq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void cargar();
  }, [cargar]);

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
    const items: Item[] = [
      ...citas
        .filter((c) => Number(c.idagente) === Number(user?.id) && String(c.idestado) !== "9")
        .map((c): Item => ({ origen: "cita", clave: `c${c.idcita}`, fecha: c.dia, hora: c.hora || "", cita: c })),
      ...tareas
        .filter((t) => t.estado === "pendiente" || t.estado === "en_curso")
        .map((t): Item => ({ origen: "tarea", clave: `t${t.id}`, fecha: t.fecha_limite, hora: t.hora || "", tarea: t })),
    ];
    const porHora = (a: Item, b: Item) => (a.hora || "99:99").localeCompare(b.hora || "99:99");
    const g = agruparPorFecha(items, (i) => i.fecha, fechaKey(new Date()));
    const ordenar = (lista: Item[]) =>
      [...lista].sort((a, b) => (a.fecha || "").localeCompare(b.fecha || "") || porHora(a, b));
    return {
      atrasadas: ordenar(g.atrasadas).reverse(),
      hoy: ordenar(g.hoy),
      manana: ordenar(g.manana),
      proximas: ordenar(g.proximas),
      sinFecha: g.sinFecha,
      hechas: tareas
        .filter((t) => t.estado === "hecha")
        .map((t): Item => ({ origen: "tarea", clave: `t${t.id}`, fecha: t.fecha_limite, hora: t.hora || "", tarea: t })),
    };
  }, [tareas, citas, user?.id]);

  const alternarSeccion = (key: string) => {
    setSeccionesCerradas((actuales) => {
      const siguientes = new Set(actuales);
      if (siguientes.has(key)) siguientes.delete(key);
      else siguientes.add(key);
      return siguientes;
    });
  };

  const cambiarPagina = (seccion: SeccionKey, pagina: number) => {
    setPaginas((actuales) => ({ ...actuales, [seccion]: pagina }));
  };

  if (loading) return <Loading />;

  const secciones = [
    { key: "atrasadas", titulo: "Atrasadas", items: grupos.atrasadas, alerta: true },
    { key: "hoy", titulo: "Hoy", items: grupos.hoy, alerta: false },
    { key: "manana", titulo: "Mañana", items: grupos.manana, alerta: false },
    { key: "proximas", titulo: "Próximas", items: grupos.proximas, alerta: false },
    { key: "sinFecha", titulo: "Sin fecha", items: grupos.sinFecha, alerta: false },
    { key: "hechas", titulo: "Hechas hoy", items: grupos.hechas, alerta: false },
  ] as const;

  const crearTextoLista = () => {
    const deHoy = grupos.hoy;
    const encabezado = [
      `*Tareas de hoy (${deHoy.length})*`,
      user?.fullname ? `Asignado a: ${user.fullname}` : "",
      `Fecha: ${new Date().toLocaleDateString("es-AR", { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" })}`,
    ].filter(Boolean);

    if (deHoy.length === 0) {
      return [...encabezado, "", "No hay tareas para hoy."].join("\n");
    }

    const detalle = deHoy.map((item, indice) => {
      const d = datosItem(item);
      return [
        `${indice + 1}. ${d.horaTexto} - *${d.titulo}*`,
        `   ${item.origen === "cita" ? "Visita" : "Tarea"}${d.detalle ? ` ${d.detalle}` : ""} | ${d.estado}`,
        `   Tel: ${d.telefono || "Sin teléfono"}`,
        `   Dirección: ${d.direccion || "Sin dirección"}`,
      ].join("\n");
    });

    return [...encabezado, "", ...detalle].join("\n");
  };

  const copiarLista = async () => {
    try {
      await copiarAlPortapapeles(crearTextoLista());
      setEstadoCopia("copiado");
    } catch (err) {
      console.error("Error copiando las tareas de hoy:", err);
      setEstadoCopia("error");
    }
    window.setTimeout(() => setEstadoCopia("idle"), 2500);
  };

  const renderItem = (item: Item, alerta: boolean) => {
    const d = datosItem(item);
    const digitos = soloDigitos(d.telefono);
    const esCita = item.origen === "cita";
    const tarea = item.origen === "tarea" ? item.tarea : null;
    const color = item.origen === "cita" ? item.cita.color || "#ea580c" : tarea?.prioridad === "alta" ? "#ef4444" : "#ea580c";

    return (
      <div
        key={item.clave}
        onClick={esCita ? () => navigate(`/inicio?dia=${item.fecha}`, { state: { citaResaltada: String(item.cita.idcita) } }) : undefined}
        style={{ borderLeftColor: color, borderLeftWidth: "6px" }}
        className={`card-event w-full rounded-xl border-2 border-[var(--card-border)] p-3.5 sm:p-4 text-left shadow-sm ${
          esCita ? "cursor-pointer transition hover:-translate-y-0.5" : ""
        } ${alerta ? "bg-red-500/[0.04] border-red-500/40" : ""}`}>
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[var(--bg-border)] mb-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-md bg-[var(--bg-surface-2)] border border-[var(--bg-border)] px-2 py-0.5 text-[11px] font-black uppercase tracking-wide text-[var(--text-primary)]">
              {esCita ? "Visita" : "Tarea"}
            </span>
            <span className="inline-flex items-center gap-1.5 text-xs font-black text-orange-600 dark:text-orange-300 bg-orange-500/15 border border-orange-500/30 px-2.5 py-1 rounded-lg">
              <Clock className="h-3.5 w-3.5 shrink-0" />
              {d.horaTexto}
            </span>
            {item.fecha && (
              <span className="text-[11px] font-bold text-[var(--text-muted)] bg-[var(--bg-surface-2)] border border-[var(--bg-border)] px-2 py-0.5 rounded-md">
                {fechaCorta(item.fecha)}
              </span>
            )}
          </div>
          <span className="rounded-full px-3 py-1 text-xs font-black text-white text-center shadow-xs" style={{ backgroundColor: color }}>
            {d.estado}
          </span>
        </div>

        <div className="mb-2.5 flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
          <h3 className="font-black text-base text-[var(--text-primary)] tracking-tight break-words">{d.titulo}</h3>
          {d.detalle && (
            <span className="inline-flex items-center text-xs font-black text-orange-500 uppercase tracking-wider">{d.detalle}</span>
          )}
        </div>

        {d.direccion && (
          <div className="mb-2.5 flex items-start gap-2 text-xs font-semibold text-[var(--text-secondary)]">
            <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-orange-500" />
            <span className="break-words leading-tight">{d.direccion}</span>
          </div>
        )}

        {tarea && tarea.notas && (
          <p className="mb-2.5 break-words text-xs font-semibold text-[var(--text-secondary)]">{tarea.notas}</p>
        )}

        <div className="flex flex-wrap gap-2 border-t border-[var(--bg-border)]/60 pt-2.5" onClick={(e) => e.stopPropagation()}>
          {tarea && tarea.estado === "pendiente" && (
            <button
              type="button"
              disabled={ocupada === tarea.id}
              onClick={() => void cambiarEstado(tarea, "en_curso")}
              className={`${BOTON_ACCION} border border-[var(--bg-border)] bg-[var(--bg-surface-2)] text-[var(--text-primary)]`}>
              Empezar
            </button>
          )}
          {tarea && (tarea.estado === "pendiente" || tarea.estado === "en_curso") && (
            <button
              type="button"
              disabled={ocupada === tarea.id}
              onClick={() => void cambiarEstado(tarea, "hecha")}
              className={`${BOTON_ACCION} bg-emerald-600 text-white`}>
              <Check className="h-4 w-4" />
              Hecha
            </button>
          )}
          {digitos && (
            <a href={`tel:${digitos}`} className={BOTON_CONTACTO}>
              <Phone className="h-4 w-4 text-orange-500" />
              Llamar
            </a>
          )}
          {digitos && (
            <a href={`https://wa.me/${digitos.length === 10 ? `1${digitos}` : digitos}`} target="_blank" rel="noopener noreferrer" className={BOTON_CONTACTO}>
              <MessageCircle className="h-4 w-4 text-orange-500" />
              WhatsApp
            </a>
          )}
          {d.direccion && (
            <a
              href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(d.direccion)}`}
              target="_blank"
              rel="noopener noreferrer"
              className={BOTON_CONTACTO}>
              <MapPin className="h-4 w-4 text-orange-500" />
              Maps
            </a>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="h-full min-h-0 overflow-y-auto px-1 pr-2 sm:pr-4">
      <section className="space-y-4 pb-6">
        <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--bg-border)] pb-3">
          <div>
            <div className="flex items-center gap-2 text-orange-500 font-extrabold text-xs uppercase tracking-wider">
              <UserRoundCheck className="h-4 w-4" />
              <span>Mi Trabajo Diario</span>
            </div>
            <h1 className="mt-1 text-2xl font-black tracking-tight text-[var(--text-primary)]">Mis Tareas Asignadas</h1>
          </div>

          <div className="flex flex-wrap items-center justify-between sm:justify-end gap-2">
            <span className="text-xs font-extrabold text-[var(--text-muted)]">{user?.fullname}</span>
            {!permisosCargando && puede("tareas.crear") && (
              <button type="button" onClick={() => setNueva(true)} className="btn-primary min-h-11">
                <Plus className="h-4 w-4" />
                Nueva tarea
              </button>
            )}
            <button
              type="button"
              onClick={() => void copiarLista()}
              aria-label="Copiar tareas de hoy"
              title="Copiar tareas de hoy"
              className={`btn-secondary min-h-11 px-3 text-xs font-black transition ${
                estadoCopia === "copiado" ? "bg-emerald-600 text-white border-emerald-600" : ""
              }`}>
              {estadoCopia === "copiado" ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
              <span>{estadoCopia === "copiado" ? "¡Lista Copiada!" : estadoCopia === "error" ? "Error" : "Copiar Tareas de Hoy"}</span>
            </button>
          </div>
        </header>

        {error && (
          <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm font-semibold text-red-300">
            {error}
          </div>
        )}

        {secciones
          .filter((s) => s.items.length > 0 || ["atrasadas", "hoy", "manana", "proximas"].includes(s.key))
          .map((seccion) => {
            const cerrada = seccionesCerradas.has(seccion.key);
            const totalPaginas = Math.max(1, Math.ceil(seccion.items.length / TAREAS_POR_PAGINA));
            const paginaActual = Math.min(paginas[seccion.key], totalPaginas);
            const inicioPagina = (paginaActual - 1) * TAREAS_POR_PAGINA;
            const paginados = seccion.items.slice(inicioPagina, inicioPagina + TAREAS_POR_PAGINA);

            return (
              <section key={seccion.key} className="border-b border-[var(--bg-border)] pb-4 last:border-0">
                <button
                  type="button"
                  onClick={() => alternarSeccion(seccion.key)}
                  aria-expanded={!cerrada}
                  className="mb-3 flex min-h-11 w-full items-center gap-2 rounded-xl p-2 text-left hover:bg-[var(--color-primary-l)] transition cursor-pointer">
                  {seccion.alerta ? (
                    <AlertTriangle className="h-5 w-5 shrink-0 text-red-500" />
                  ) : (
                    <CalendarDays className="h-5 w-5 shrink-0 text-orange-500" />
                  )}
                  <h2 className={`flex-1 text-lg font-black ${seccion.alerta ? "text-red-500" : "text-[var(--text-primary)]"}`}>
                    {seccion.titulo}
                  </h2>
                  <span className="rounded-full bg-[var(--bg-surface-2)] border border-[var(--bg-border)] px-2.5 py-0.5 text-xs font-black text-[var(--text-primary)]">
                    {seccion.items.length}
                  </span>
                  <ChevronDown className={`h-5 w-5 text-[var(--text-muted)] transition-transform duration-200 ${cerrada ? "-rotate-90" : ""}`} />
                </button>

                {!cerrada &&
                  (seccion.items.length === 0 ? (
                    <p className="px-3 py-4 text-xs font-semibold text-[var(--text-muted)] italic bg-[var(--bg-surface-2)] rounded-xl border border-[var(--bg-border)]">
                      No hay tareas programadas en este grupo.
                    </p>
                  ) : (
                    <div className="space-y-3">
                      {paginados.map((item) => renderItem(item, seccion.alerta))}

                      {totalPaginas > 1 && (
                        <div className="flex flex-col gap-2 px-1 pt-2 text-xs text-[var(--text-muted)] sm:flex-row sm:items-center sm:justify-between">
                          <span>
                            Mostrando {inicioPagina + 1}-{Math.min(inicioPagina + TAREAS_POR_PAGINA, seccion.items.length)} de {seccion.items.length}
                          </span>
                          <div className="flex items-center justify-between gap-2 sm:justify-end">
                            <button
                              type="button"
                              aria-label={`Página anterior de ${seccion.titulo}`}
                              disabled={paginaActual === 1}
                              onClick={() => cambiarPagina(seccion.key, paginaActual - 1)}
                              className="btn-icon p-1.5 disabled:opacity-30">
                              <ChevronLeft className="h-4 w-4" />
                            </button>
                            <span className="min-w-24 text-center font-bold text-[var(--text-primary)]">
                              Página {paginaActual} de {totalPaginas}
                            </span>
                            <button
                              type="button"
                              aria-label={`Página siguiente de ${seccion.titulo}`}
                              disabled={paginaActual === totalPaginas}
                              onClick={() => cambiarPagina(seccion.key, paginaActual + 1)}
                              className="btn-icon p-1.5 disabled:opacity-30">
                              <ChevronRight className="h-4 w-4" />
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
              </section>
            );
          })}
      </section>

      <NuevaTareaModal
        abierta={nueva}
        onCerrar={() => setNueva(false)}
        onCreada={() => void cargar()}
        asignadoFijo={puede("tareas.asignar") || !user?.id ? undefined : Number(user.id)}
      />
    </div>
  );
}
