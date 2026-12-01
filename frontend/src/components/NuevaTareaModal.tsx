import { useEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../auth/AuthContext";
import { fechaKey } from "../lib/permisos";
import type { Asignable, Prioridad, Tarea } from "../types/tareas";

type ClienteBusqueda = { id: number; nombre: string; telefono?: string | null; domicilio?: string | null };

type Props = {
  abierta: boolean;
  onCerrar: () => void;
  onCreada: (t: Tarea) => void;
  /** Si viene, "Para quién" queda fijo en esa persona. */
  asignadoFijo?: number;
};

const etiqueta = "block text-sm font-bold";

function mensajeError(err: unknown, porDefecto: string) {
  return err instanceof Error && err.message ? err.message : porDefecto;
}

export default function NuevaTareaModal({ abierta, onCerrar, onCreada, asignadoFijo }: Props) {
  const { user } = useAuth();
  const [asignables, setAsignables] = useState<Asignable[]>([]);
  const [titulo, setTitulo] = useState("");
  const [asignado, setAsignado] = useState("");
  const [fecha, setFecha] = useState(fechaKey(new Date()));
  const [hora, setHora] = useState("");
  const [prioridad, setPrioridad] = useState<Prioridad>("normal");
  const [notas, setNotas] = useState("");
  const [cliente, setCliente] = useState<ClienteBusqueda | null>(null);
  const [busqueda, setBusqueda] = useState("");
  const [resultados, setResultados] = useState<ClienteBusqueda[]>([]);
  const [telefono, setTelefono] = useState("");
  const [direccion, setDireccion] = useState("");
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");
  const seq = useRef(0);
  const origenFoco = useRef<HTMLElement | null>(null);
  const mousedownEnFondo = useRef(false);
  const guardandoRef = useRef(false);
  guardandoRef.current = guardando;
  const onCerrarRef = useRef(onCerrar);
  onCerrarRef.current = onCerrar;
  const tituloRef = useRef<HTMLInputElement>(null);
  // Mientras está cerrada, el foco es del elemento que luego la abrirá.
  if (!abierta && typeof document !== "undefined") origenFoco.current = document.activeElement as HTMLElement | null;

  // Foco: recuerda quién abrió la ventana y lo devuelve al cerrar; Escape cierra.
  useEffect(() => {
    if (!abierta) return;
    tituloRef.current?.focus();
    const alTeclear = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !guardandoRef.current) onCerrarRef.current();
    };
    document.addEventListener("keydown", alTeclear);
    return () => {
      document.removeEventListener("keydown", alTeclear);
      origenFoco.current?.focus?.();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abierta]);

  // Al abrir: reinicia el formulario y carga a quién se puede asignar.
  useEffect(() => {
    if (!abierta) return;
    setTitulo("");
    setFecha(fechaKey(new Date()));
    setHora("");
    setPrioridad("normal");
    setNotas("");
    setCliente(null);
    setBusqueda("");
    setResultados([]);
    setTelefono("");
    setDireccion("");
    setError("");
    setAsignado(asignadoFijo !== undefined ? String(asignadoFijo) : "");
    let activo = true;
    api<{ usuarios: Asignable[] }>("/api/tareas/asignables")
      .then((d) => {
        if (!activo) return;
        const lista = d.usuarios ?? [];
        setAsignables(lista);
        setAsignado((actual) => {
          if (actual) return actual;
          const yo = lista.find((u) => String(u.id) === String(user?.id));
          return String((yo ?? lista[0])?.id ?? "");
        });
      })
      .catch((err) => {
        if (activo) setError(mensajeError(err, "No se pudo cargar la lista de personas"));
      });
    return () => {
      activo = false;
    };
  }, [abierta, asignadoFijo, user?.id]);

  // Buscador de clientes (con espera y descartando respuestas viejas).
  useEffect(() => {
    const q = busqueda.trim();
    if (!abierta || cliente || q.length < 2) {
      setResultados([]);
      return;
    }
    const mio = ++seq.current;
    const t = window.setTimeout(() => {
      api<ClienteBusqueda[]>(`/api/clientes/buscar?q=${encodeURIComponent(q)}`)
        .then((lista) => {
          if (mio !== seq.current) return;
          const vistos = new Set<number>();
          const unicos = (Array.isArray(lista) ? lista : []).filter((c) => {
            if (vistos.has(c.id)) return false;
            vistos.add(c.id);
            return true;
          });
          setResultados(unicos.slice(0, 8));
        })
        .catch(() => {
          if (mio === seq.current) setResultados([]);
        });
    }, 250);
    return () => window.clearTimeout(t);
  }, [busqueda, cliente, abierta]);

  if (!abierta) return null;

  const fijo = asignadoFijo !== undefined || asignables.length <= 1;

  const guardar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (guardando) return;
    if (!titulo.trim()) {
      setError("Escribe un título");
      return;
    }
    if (!asignado) {
      setError("Elige para quién es la tarea");
      return;
    }
    setGuardando(true);
    setError("");
    const cuerpo: Record<string, unknown> = {
      titulo: titulo.trim(),
      asignado: Number(asignado),
      fecha_limite: fecha || null,
      hora: fecha && hora ? hora : null,
      prioridad,
      notas: notas.trim() || null,
    };
    if (cliente) cuerpo.idcliente = cliente.id;
    else {
      if (telefono.trim()) cuerpo.telefono = telefono.trim();
      if (direccion.trim()) cuerpo.direccion = direccion.trim();
    }
    try {
      const d = await api<{ tarea: Tarea }>("/api/tareas", { method: "POST", body: JSON.stringify(cuerpo) });
      onCreada(d.tarea);
      onCerrar();
    } catch (err) {
      setError(mensajeError(err, "No se pudo crear la tarea"));
    } finally {
      setGuardando(false);
    }
  };

  return (
    <div
      className="modal-overlay"
      onMouseDown={(e) => {
        mousedownEnFondo.current = e.target === e.currentTarget;
      }}
      onMouseUp={(e) => {
        if (mousedownEnFondo.current && e.target === e.currentTarget && !guardando) onCerrar();
        mousedownEnFondo.current = false;
      }}>
      <form
        onSubmit={guardar}
        role="dialog"
        aria-modal="true"
        aria-labelledby="nueva-tarea-titulo"
        className="modal w-full max-w-xl"
      >
        <div className="modal-header">
          <h2 id="nueva-tarea-titulo" className="text-lg font-black">
            Nueva tarea
          </h2>
          <button type="button" onClick={onCerrar} aria-label="Cerrar" className="btn-icon">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="modal-body space-y-4">
          {error && (
            <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm font-semibold text-red-300">
              {error}
            </div>
          )}

          <label className={etiqueta}>
            Título *
            <input
              ref={tituloRef}
              required
              maxLength={200}
              value={titulo}
              onChange={(e) => setTitulo(e.target.value)}
              placeholder="Ej. Revisar IP de la cámara de bodega"
              className="mt-1 w-full"
            />
          </label>

          <div className="grid gap-4 sm:grid-cols-2">
            <label className={etiqueta}>
              Para quién *
              <select value={asignado} onChange={(e) => setAsignado(e.target.value)} disabled={fijo} className="mt-1 w-full">
                {asignables.length === 0 && asignado && <option value={asignado}>Yo</option>}
                {asignables.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.fullname}
                  </option>
                ))}
              </select>
            </label>
            <label className={etiqueta}>
              Prioridad
              <select value={prioridad} onChange={(e) => setPrioridad(e.target.value as Prioridad)} className="mt-1 w-full">
                <option value="baja">Baja</option>
                <option value="normal">Normal</option>
                <option value="alta">Alta</option>
              </select>
            </label>
            <label className={etiqueta}>
              Fecha
              <input type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} className="mt-1 w-full" />
            </label>
            <label className={etiqueta}>
              Hora (opcional)
              <input type="time" value={hora} onChange={(e) => setHora(e.target.value)} disabled={!fecha} className="mt-1 w-full" />
            </label>
          </div>

          <div>
            <span className={etiqueta}>Cliente (opcional)</span>
            {cliente ? (
              <div className="mt-1 flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-sm">
                <span className="min-w-0 truncate font-semibold">{cliente.nombre}</span>
                <button type="button" onClick={() => setCliente(null)} className="text-xs font-bold text-[var(--primary)]">
                  Quitar
                </button>
              </div>
            ) : (
              <div className="relative mt-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-3)]" />
                <input
                  value={busqueda}
                  onChange={(e) => setBusqueda(e.target.value)}
                  placeholder="Buscar por nombre o teléfono"
                  aria-label="Buscar cliente"
                  className="w-full !pl-9"
                />
                {resultados.length > 0 && (
                  <ul className="absolute z-10 mt-1 max-h-56 w-full overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--surface)] shadow-lg">
                    {resultados.map((c) => (
                      <li key={c.id}>
                        <button
                          type="button"
                          onClick={() => {
                            setCliente(c);
                            setBusqueda("");
                            setResultados([]);
                          }}
                          className="block w-full px-3 py-2 text-left text-sm hover:bg-[var(--surface-raised)]">
                          <span className="font-semibold">{c.nombre}</span>
                          {c.telefono && <span className="ml-2 text-xs text-[var(--text-3)]">{c.telefono}</span>}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>

          {!cliente && (
            <div className="grid gap-4 sm:grid-cols-2">
              <label className={etiqueta}>
                Teléfono (opcional)
                <input maxLength={50} value={telefono} onChange={(e) => setTelefono(e.target.value)} className="mt-1 w-full" />
              </label>
              <label className={etiqueta}>
                Dirección (opcional)
                <input maxLength={255} value={direccion} onChange={(e) => setDireccion(e.target.value)} className="mt-1 w-full" />
              </label>
            </div>
          )}

          <label className={etiqueta}>
            Notas
            <textarea rows={3} value={notas} onChange={(e) => setNotas(e.target.value)} className="mt-1 w-full" />
          </label>
        </div>

        <div className="modal-footer">
          <button type="button" onClick={onCerrar} className="btn-secondary">
            Cancelar
          </button>
          <button type="submit" disabled={guardando} className="btn-primary">
            {guardando ? "Guardando..." : "Crear tarea"}
          </button>
        </div>
      </form>
    </div>
  );
}
