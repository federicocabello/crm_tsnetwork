import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, X } from "lucide-react";
import { api } from "../lib/api";

type Permiso = {
  clave: string;
  titulo: string;
  descripcion?: string | null;
  valor: boolean;
  por_defecto: boolean;
  editable: boolean;
};

type Modulo = {
  modulo: string;
  titulo: string;
  activos: number;
  total: number;
  permisos: Permiso[];
};

type Respuesta = {
  usuario: { id: number; fullname: string; rol: string };
  modulos: Modulo[];
};

type Props = { idusuario: number; onCerrar: () => void };

function mensajeError(err: unknown, porDefecto: string) {
  return err instanceof Error && err.message ? err.message : porDefecto;
}

export default function PermisosUsuario({ idusuario, onCerrar }: Props) {
  const [datos, setDatos] = useState<Respuesta | null>(null);
  // Estado de los interruptores en pantalla (clave -> valor).
  const [valores, setValores] = useState<Record<string, boolean>>({});
  const [cerrados, setCerrados] = useState<Record<string, boolean>>({});
  const [cargando, setCargando] = useState(true);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");
  const origenFoco = useRef<HTMLElement | null>(null);
  const mousedownEnFondo = useRef(false);
  const guardandoRef = useRef(false);
  guardandoRef.current = guardando;
  const onCerrarRef = useRef(onCerrar);
  onCerrarRef.current = onCerrar;
  const dialogoRef = useRef<HTMLDivElement>(null);

  // Foco: recuerda quién abrió la ventana y lo devuelve al cerrar; Escape cierra.
  useEffect(() => {
    origenFoco.current = document.activeElement as HTMLElement | null;
    dialogoRef.current?.focus();
    const alTeclear = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !guardandoRef.current) onCerrarRef.current();
    };
    document.addEventListener("keydown", alTeclear);
    return () => {
      document.removeEventListener("keydown", alTeclear);
      origenFoco.current?.focus?.();
    };
  }, []);

  const aplicar = (d: Respuesta) => {
    const v: Record<string, boolean> = {};
    d.modulos.forEach((m) => m.permisos.forEach((p) => (v[p.clave] = p.valor)));
    setDatos(d);
    setValores(v);
  };

  useEffect(() => {
    let activo = true;
    setCargando(true);
    setError("");
    api<Respuesta>(`/api/configuracion/permisos/${idusuario}`)
      .then((d) => {
        if (activo) aplicar(d);
      })
      .catch((err) => {
        if (activo) setError(mensajeError(err, "No se pudieron cargar los permisos"));
      })
      .finally(() => {
        if (activo) setCargando(false);
      });
    return () => {
      activo = false;
    };
  }, [idusuario]);

  const cambiar = (clave: string, valor: boolean) => {
    setValores((v) => ({ ...v, [clave]: valor }));
    setAviso("");
  };

  const marcarModulo = (m: Modulo, valor: boolean) => {
    setValores((v) => {
      const nuevo = { ...v };
      m.permisos.forEach((p) => {
        if (p.editable) nuevo[p.clave] = valor;
      });
      return nuevo;
    });
    setAviso("");
  };

  const guardar = async () => {
    if (!datos || guardando) return;
    // Solo se envían los permisos editables que cambiaron (siempre booleanos).
    const cambios: Record<string, boolean> = {};
    datos.modulos.forEach((m) =>
      m.permisos.forEach((p) => {
        if (p.editable && valores[p.clave] !== p.valor) cambios[p.clave] = valores[p.clave] === true;
      }),
    );
    if (Object.keys(cambios).length === 0) {
      setAviso("No hay cambios que guardar");
      return;
    }
    setGuardando(true);
    setError("");
    setAviso("");
    try {
      const d = await api<Respuesta>(`/api/configuracion/permisos/${idusuario}`, {
        method: "PUT",
        body: JSON.stringify({ permisos: cambios }),
      });
      aplicar(d);
      setAviso("Permisos guardados");
    } catch (err) {
      setError(mensajeError(err, "No se pudieron guardar los permisos"));
    } finally {
      setGuardando(false);
    }
  };

  const hayEditables = datos?.modulos.some((m) => m.permisos.some((p) => p.editable)) ?? false;

  return (
    <div
      className="modal-overlay"
      onMouseDown={(e) => {
        mousedownEnFondo.current = e.target === e.currentTarget;
      }}
      onMouseUp={(e) => {
        if (mousedownEnFondo.current && e.target === e.currentTarget && !guardando) onCerrar();
        mousedownEnFondo.current = false;
      }}
    >
      <div
        ref={dialogoRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="permisos-usuario-titulo"
        className="modal w-full max-w-xl"
      >
        <div className="modal-header">
          <h2 id="permisos-usuario-titulo" className="text-lg font-black">
            {datos ? `Permisos de ${datos.usuario.fullname} (${datos.usuario.rol})` : "Permisos"}
          </h2>
          <button type="button" onClick={onCerrar} disabled={guardando} aria-label="Cerrar" className="btn-icon">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="modal-body space-y-4">
          {error && (
            <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm font-semibold text-red-300">
              {error}
            </div>
          )}
          {aviso && !error && (
            <div role="status" className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm font-semibold text-emerald-300">
              {aviso}
            </div>
          )}
          {cargando && <p className="text-sm text-[var(--text-3)]">Cargando permisos...</p>}
          {datos && !hayEditables && (
            <p className="text-sm text-[var(--text-3)]">Los permisos de este usuario no se pueden modificar.</p>
          )}

          {datos?.modulos.map((m) => {
            const abierto = !cerrados[m.modulo];
            const activos = m.permisos.filter((p) => valores[p.clave]).length;
            const editables = m.permisos.some((p) => p.editable);
            const idPanel = `permisos-modulo-${m.modulo}`;
            return (
              <section key={m.modulo} className="rounded-xl border border-[var(--border)]">
                <button
                  type="button"
                  aria-expanded={abierto}
                  aria-controls={idPanel}
                  onClick={() => setCerrados((c) => ({ ...c, [m.modulo]: abierto }))}
                  className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left"
                >
                  <span className="flex items-center gap-1.5 font-bold">
                    {abierto ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    {m.titulo}
                  </span>
                  <span className="text-xs font-semibold text-[var(--text-3)]">
                    Activos {activos} de {m.total}
                  </span>
                </button>

                {abierto && (
                  <div id={idPanel} className="space-y-1 border-t border-[var(--border)] px-3 py-2">
                    <ul className="divide-y divide-[var(--border)]">
                      {m.permisos.map((p) => {
                        const valor = valores[p.clave] === true;
                        const idTitulo = `permiso-${p.clave}`;
                        return (
                          <li key={p.clave} className="flex items-center justify-between gap-3 py-2">
                            <div className="min-w-0">
                              <div id={idTitulo} className="text-sm font-semibold">
                                {p.titulo}
                              </div>
                              {p.descripcion && <div className="text-xs text-[var(--text-3)]">{p.descripcion}</div>}
                              {valor === p.por_defecto && (
                                <div className="text-xs italic text-[var(--text-3)]">Valor por defecto del rol</div>
                              )}
                            </div>
                            <button
                              type="button"
                              role="switch"
                              aria-checked={valor}
                              aria-labelledby={idTitulo}
                              disabled={!p.editable || guardando}
                              onClick={() => cambiar(p.clave, !valor)}
                              className={`relative h-6 w-11 shrink-0 rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                                valor ? "bg-[var(--primary)]" : "bg-[var(--border)]"
                              }`}
                            >
                              <span
                                className={`absolute left-0.5 top-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform ${
                                  valor ? "translate-x-5" : ""
                                }`}
                              />
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                    {editables && (
                      <div className="flex gap-3 pt-1">
                        <button
                          type="button"
                          disabled={guardando}
                          onClick={() => marcarModulo(m, true)}
                          className="text-xs font-bold text-[var(--primary)]"
                        >
                          Seleccionar todos
                        </button>
                        <button
                          type="button"
                          disabled={guardando}
                          onClick={() => marcarModulo(m, false)}
                          className="text-xs font-bold text-[var(--primary)]"
                        >
                          Quitar todos
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </section>
            );
          })}
        </div>

        <div className="modal-footer">
          <button type="button" onClick={onCerrar} disabled={guardando} className="btn-secondary">
            Cerrar
          </button>
          <button type="button" onClick={guardar} disabled={guardando || !datos || !hayEditables} className="btn-primary">
            {guardando ? "Guardando..." : "Guardar"}
          </button>
        </div>
      </div>
    </div>
  );
}
