import { authFetch } from "../lib/api";
import { useEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ClipboardList, Drill, Wrench, CircleDollarSign, Files, Home, Phone, Loader2, Save } from 'lucide-react';
import type { Usuarios } from "../types/auth";
import DatePicker from "react-datepicker";
import Cotizador from "./Cotizador";
import "react-datepicker/dist/react-datepicker.css";
import { useNavigate } from "react-router-dom";
import { agendaDayClassName, dateKeyToDate, formatDateKey, isSelectableAgendaDate, isSundayKey } from "../utils/agendaFechas";
import { api, getToken } from "../lib/api";

type Cliente = {
  id: number;
  nombre: string;
  telefono: string;
  domicilio: string;
};

type EstadoCita = {
  id: string;
  estado: string;
  color?: string;
};

type FormularioCamarasExistenteProps = {
  tipoRegistro?: "camaras" | "internet";
};

const API_URL = import.meta.env.VITE_API_BASE_URL || "";

export default function FormularioCamarasExistente({ tipoRegistro = "camaras" }: FormularioCamarasExistenteProps) {
  const esInternet = tipoRegistro === "internet";
  const [estadoInternet, setEstadoInternet] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const [resultados, setResultados] = useState<Cliente[]>([]);
  const [clienteSeleccionado, setClienteSeleccionado] = useState<Cliente | null>(null);
  const [mostrarMenu, setMostrarMenu] = useState(false);
  const [loading, setLoading] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const guardadoEnCurso = useRef(false);
  const [users, setUsers] = useState<Usuarios[]>([]);
  const [citasEstados, setCitasEstados] = useState<EstadoCita[]>([]);
  const { user } = useAuth();
  const navigate = useNavigate();

        type Presupuesto = { productos: Record<number, { cantidad: number; costo: string; precioFinal: string }>; descuento: number }
  
      type Formulario = {
        fecha: string,
        asignado: string,
        presupuesto: Presupuesto,
      };
  
      const [formRegistro, setFormRegistro] = useState<Formulario>({
        fecha: '',
        asignado: user?.id || "",
        presupuesto: {} as Presupuesto,
      });

  const [opcionTipoInstalacion, setOpcionTipoInstalacion] = useState<"instalacion" | "soporte" | null>(null);

  const contenedorRef = useRef<HTMLDivElement | null>(null);

  const cargarEstados = async () => {
    try {
      const res = await authFetch(`${API_URL}/api/configuracion`, {
        headers: { Authorization: `Bearer ${getToken() || ""}` },
      });
      if (res.ok) {
        const data = await res.json();
        setCitasEstados(data.citas_estados || []);
      }
    } catch (error) {
      console.error("Error al cargar estados de cita:", error);
    }
  };

  useEffect(() => {
    const buscarClientes = async () => {
      const texto = busqueda.trim();

      if (texto.length < 2) {
        setResultados([]);
        return;
      }

      if (clienteSeleccionado && texto === clienteSeleccionado.nombre.trim()) {
        setResultados([]);
        setMostrarMenu(false);
        return;
      }

      try {
        setLoading(true);

        const res = await authFetch(
          `${API_URL}/api/clientes/buscar?q=${encodeURIComponent(texto)}`
        );

        if (!res.ok) {
          console.error("Error buscando clientes:", res.status);
          setResultados([]);
          return;
        }

        const data: Cliente[] = await res.json();
        setResultados(data);
        setMostrarMenu(true);
      } catch (error) {
        console.error("Error de conexión:", error);
        setResultados([]);
      } finally {
        setLoading(false);
      }
    };

    const timeout = setTimeout(() => {
      buscarClientes();
    }, 300);

    return () => clearTimeout(timeout);
  }, [busqueda, clienteSeleccionado]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        contenedorRef.current &&
        !contenedorRef.current.contains(event.target as Node)
      ) {
        setMostrarMenu(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

      const seleccionarCliente = (cliente: Cliente) => {
        setMostrarMenu(false);
        setResultados([]);
        setClienteSeleccionado(cliente);
        setBusqueda(cliente.nombre);
      };

      const handleInputChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
        const { name, value } = e.target;
        setFormRegistro((prev) => ({
          ...prev,
          [name]: value,
        }));
      };

      const handleInputChangeCliente = (e: React.ChangeEvent<HTMLInputElement>) => {
        const { name, value } = e.target;
        if (!clienteSeleccionado) return;
        setClienteSeleccionado((prev) => prev ? ({ ...prev, [name]: value }) : null);
      }
  
      const [presupuesto, setPresupuesto] = useState<Presupuesto | null>(null);
      const [openPresupuesto, setOpenPresupuesto] = useState(false);
  
      const handleSubmitPresupuesto = (data: Presupuesto) => {
        setPresupuesto(data);
      };
    
      const handleCloseModal = (close: boolean) => {
        setOpenPresupuesto(close);
      };
  
      const [notas, setNotas] = useState("")
  
      type Preguntas = {
          atico: "espacioso" | "espuma" | "no tiene" | null;
          cableado: "red" | "coaxial" | "no tiene" | null;
          modelonvr?: string;
      }
      
      const [respuestas, setRespuestas] = useState<Preguntas>({
          atico: null,
          cableado: null,
          modelonvr: '',
      });
  
      const cargarUsuarios = async () => {
        try {
          const res = await authFetch(`${API_URL}/api/usuarios`, {
            method: "GET",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${getToken() || ""}`,
            },
          });
          if (res.ok) {
            const data: Usuarios[] = await res.json();
            setUsers(data);
          }
        } catch (error) {
          console.error("Error al cargar usuarios:", error);
        }
      };
      
      useEffect(() => {
        cargarUsuarios();
        cargarEstados();
      }, []);
  
      const [horaMostrar, setHoraMostrar] = useState<Date | null>(null);
      const [hora, setHora] = useState("");
  
    const handleHoraChange = ( date: Date | null) => {
      setHoraMostrar(date);
      if (date) {
        const formattedTime = `${date.getHours()}:${String(date.getMinutes()).padStart(2, '0')}`;
        setHora(formattedTime);
      }
    }
  
    const opcionClase = (activo: boolean) =>
      `rounded-lg border px-2.5 py-1.5 text-xs font-extrabold cursor-pointer transition-all ${
        activo
          ? "bg-orange-600 text-white border-orange-600 shadow-md"
          : "bg-[var(--bg-surface-2)] text-[var(--text-primary)] border-[var(--bg-border)] hover:border-orange-500 hover:text-orange-500"
      }`;

      const subirArchivos = async (idCita: number | string) => {
        if (files.length === 0) return;

        const formData = new FormData();

        files.forEach((file) => {
          formData.append("archivos", file);
        });

        const res = await authFetch(`${API_URL}/api/citas/${idCita}/archivos`, {
          method: "POST",
          headers: { Authorization: `Bearer ${getToken() || ""}` },
          body: formData,
        });

        if (!res.ok) {
          const error = await res.text();
          throw new Error(`No se pudieron adjuntar los archivos (HTTP ${res.status}). ${error.slice(0, 150)}`);
        }
      };
  
      const submitFormularioCamarasTiene = async (e: React.FormEvent) => {
          e.preventDefault();
          if (guardadoEnCurso.current) return;
          if (isSundayKey(formRegistro.fecha)) {
            alert("No se pueden agendar visitas los domingos.");
            return;
          }
          guardadoEnCurso.current = true;
          setGuardando(true);
    
          const datosCompletos = {
          datos: formRegistro,
          preguntas: respuestas,
          user: user,
          notas: notas,
          hora: hora,
          opcionTipoInstalacion: opcionTipoInstalacion,
          presupuesto: presupuesto,
          tipoRegistro: tipoRegistro,
          estadoCita: estadoInternet,
          clienteSeleccionado: clienteSeleccionado,
          };
          try {
          const data = await api<{ id_cita: number }>("/api/nuevo-registro/camaras/tiene/existente", {
              method: "POST",
              body: JSON.stringify(datosCompletos),
          });
          if (data.id_cita) {
            try {
              await subirArchivos(data.id_cita);
            } catch {
              alert(`El registro ${data.id_cita} se guardó, pero los archivos no se pudieron subir. Puedes adjuntarlos desde la cita; no crees el registro nuevamente.`);
            }
          }
          navigate("/inicio");
          } catch (error) {
          alert(error instanceof Error ? error.message : "No se pudo enviar el formulario. Intenta nuevamente.");
          console.error("Error en la conexión con el backend", error);
          } finally {
          guardadoEnCurso.current = false;
          setGuardando(false);
          }
      };

      const [files, setFiles] = useState<File[]>([]);

  return (
    <div>
      <div ref={contenedorRef}>
        <label className="mb-1 block text-xs text-[var(--text-3)]">Buscar cliente</label>
        <input
          type="text"
          value={busqueda}
          onChange={(e) => {
            setBusqueda(e.target.value);
            setClienteSeleccionado(null);
          }}
          onFocus={() => {
            if (!clienteSeleccionado && resultados.length > 0) setMostrarMenu(true);
          }}
          placeholder="Escribe nombre o teléfono..."
          className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-white outline-none focus:border-orange-500/40"
        />

        {mostrarMenu && resultados.length > 0 && (
          <div className="absolute z-20 mt-1 max-h-60 w-1/4 overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--surface)] shadow-lg">
            {resultados.map((cliente) => (
              <button
                type="button"
                key={cliente.id}
                onClick={() => seleccionarCliente(cliente)}
                className="flex w-full flex-col px-3 py-2 text-left hover:bg-[var(--surface-raised)]"
              >
                <span className="text-sm font-semibold text-white">{cliente.nombre}</span>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-[var(--text-3)] flex items-center gap-1"><Phone className="w-3 h-3" />{cliente.telefono}</span>
                  {cliente.domicilio && (<span className="text-xs text-[var(--text-3)] flex items-center gap-1"><Home className="w-3 h-3" />{cliente.domicilio}</span>)}
                </div>
              </button>
            ))}
          </div>
        )}

        {loading && (
          <div className="mt-1 text-xs text-[var(--text-3)]">Buscando...</div>
        )}

        {clienteSeleccionado && (
        <div>
            <div className="rounded-xl border border-green-500/30 bg-green-500/10 px-3 py-2 text-xs text-green-300 my-3">
              Cliente seleccionado: <strong>{clienteSeleccionado.nombre}</strong> (ID {clienteSeleccionado.id})
            </div>

            <div className="flex flex-col gap-1">
              <label className="text-xs text-[var(--text-3)]">Teléfono</label>
              <input
                type="tel"
                name="telefono"
                placeholder="(+1) 000-0000"
                className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-sm outline-none focus:border-orange-500/40"
                value={clienteSeleccionado.telefono}
                onChange={handleInputChangeCliente}
              />
            </div>

            <div className="flex flex-col gap-1 mt-2">
              <label className="text-xs text-[var(--text-3)]">Dirección</label>
              <input
                type="text"
                name="domicilio"
                placeholder="Dirección"
                className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-sm outline-none focus:border-orange-500/40 uppercase"
                value={clienteSeleccionado.domicilio}
                onChange={handleInputChangeCliente}
              />
            </div>
        </div>
        )}

        <div className="flex flex-col gap-1 mt-3">
            <textarea
            name="notas"
            placeholder="Notas..."
            rows={5}
            className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-sm outline-none focus:border-orange-500/40"
            value={notas}
            onChange={(e) => setNotas(e.target.value)}
            />
            {!esInternet && opcionTipoInstalacion == "instalacion" && (
            <div className="text-xs italic transition-all mt-1 text-[var(--text-3)]">ACLARACIÓN: preguntar si utiliza alguna aplicación y <strong className="text-red-500">solicitar credenciales.</strong> Apuntarlo en "Notas".</div>
            )}
        </div>

      </div>

                    {esInternet && (
                      <div className="flex flex-col gap-1 mt-3">
                        <label className="text-xs text-[var(--text-3)]">Estado de cita</label>
                        <select
                          value={estadoInternet}
                          onChange={(e) => setEstadoInternet(e.target.value)}
                          className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-sm outline-none focus:border-orange-500/40">
                          <option value="">Seleccionar estado</option>
                          {citasEstados.map((estado) => (
                            <option key={estado.id} value={estado.id}>
                              {estado.estado}
                            </option>
                          ))}
                        </select>
                      </div>
                    )}

                    {!esInternet && (
                    <div className="flex justify-between items-center gap-2 my-3">
                    <button className={`p-1! text-xs! w-full flex items-center justify-center gap-1 ${
                          opcionTipoInstalacion == "instalacion"
                            ? "bg-green-600 text-white border"
                            : "bg-gray-300 text-gray-800 hover:bg-gray-400"
                        }`} onClick={() => setOpcionTipoInstalacion("instalacion")}>
                            <Drill className="h-4 w-4" />
                            Instalación</button>
                    
                    <button className={`p-1! text-xs! w-full flex items-center justify-center gap-1 ${
                          opcionTipoInstalacion == "soporte"
                            ? "bg-green-600 text-white border"
                            : "bg-gray-300 text-gray-800 hover:bg-gray-400"
                        }`} onClick={() => setOpcionTipoInstalacion("soporte")}>
                        <Wrench className="h-4 w-4" />
                        Soporte</button>
                  </div>
                  )}
        
                    {!esInternet && opcionTipoInstalacion == "instalacion" && (
                        <div>
                    
                      <h2 className="text-sm font-extrabold tracking-tight flex items-center gap-1 mb-2">
                        <ClipboardList className="w-4 h-4" /><span>Datos de la instalación</span>
                      </h2>
                    
                    <div className="flex flex-col gap-3">
                      <div className="flex gap-2">
                        <div>
                          <label className="text-xs text-[var(--text-3)]">Modelo de cámara y NVR</label>
                          <input
                            type="text"
                            name="modelocamara"
                            placeholder="Modelos"
                            className="w-full rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] px-3 py-2 text-sm outline-none focus:border-orange-500/40 uppercase"
                            value={respuestas.modelonvr}
                            onChange={(e) => setRespuestas((prev) => ({ ...prev, modelonvr: e.target.value }))}
                          />
                        </div>
        
                        <div className="flex flex-col justify-end">
                    <button
                      onClick={() => setOpenPresupuesto(true)}
                      className="boton bg-green-600 hover:bg-green-800 cursor-pointer flex gap-1 items-center">
                      <CircleDollarSign className="h-4 w-4" />
                      Presupuesto
                    </button>
                    </div>
                      </div>
        
                      {openPresupuesto && (
                        <Cotizador
                          onClose={handleCloseModal}
                          setCotizacion={handleSubmitPresupuesto}
  cotizacionInicial={presupuesto}
                          categoriaServicio="camaras"
                        />
                      )}
        
                        <div>
                            <div className="flex flex-col gap-1">
                                <label className="text-xs text-[var(--text-3)]">Ático</label>
                                <div className="flex gap-1">
                                <div
                                    onClick={() => setRespuestas((prev) => ({ ...prev, atico: "espacioso" }))}
                                    className={opcionClase(respuestas.atico == "espacioso")}
                                >
                                    Espacioso
                                </div>
                                <div
                                    onClick={() => setRespuestas((prev) => ({ ...prev, atico: "espuma" }))}
                                    className={opcionClase(respuestas.atico == "espuma")}
                                >
                                    Espuma (FOAM)
                                </div>
                                <div
                                    onClick={() => setRespuestas((prev) => ({ ...prev, atico: "no tiene" }))}
                                    className={opcionClase(respuestas.atico == "no tiene")}
                                >
                                    No tiene
                                </div>
                                </div>
                            </div>
                        </div>
        
                        <div className="flex flex-col gap-1">
                            <label className="text-xs text-[var(--text-3)]">Cableado</label>
                            <div className="flex gap-1">
                            <div
                                onClick={() => setRespuestas((prev) => ({ ...prev, cableado: "red" }))}
                                className={opcionClase(respuestas.cableado == "red")}
                            >
                                Red
                            </div>
                            <div
                                onClick={() => setRespuestas((prev) => ({ ...prev, cableado: "coaxial" }))}
                                className={opcionClase(respuestas.cableado == "coaxial")}
                            >
                                Coaxial
                            </div>
                            <div
                                onClick={() => setRespuestas((prev) => ({ ...prev, cableado: "no tiene" }))}
                                className={opcionClase(respuestas.cableado == "no tiene")}
                            >
                                No tiene, hay que cablear
                            </div>
                            </div>
                        </div>
        
                    </div>
                    </div>
                    )}
        
        {/* FILA DE FECHA, HORA Y ARCHIVOS - 100% RESPONSIVA */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-2 border-t border-[var(--bg-border)]">
          <div>
            <label className="text-xs font-bold text-[var(--text-muted)] block mb-1">Fecha Visita</label>
            <DatePicker
              selected={dateKeyToDate(formRegistro.fecha)}
              onChange={(date: Date | null) => {
                setFormRegistro((prev) => ({
                  ...prev,
                  fecha: date ? formatDateKey(date) : "",
                }));
              }}
              filterDate={isSelectableAgendaDate}
              dayClassName={agendaDayClassName}
              dateFormat="MM/dd/yyyy"
              placeholderText="Seleccionar"
              className="w-full rounded-xl border border-[var(--bg-border)] bg-[var(--bg-input)] text-[var(--text-primary)] px-2.5 py-2 text-xs font-bold outline-none focus:border-orange-500 cursor-pointer"
              wrapperClassName="w-full"
              calendarClassName="agenda-datepicker"
            />
          </div>
          
          <div>
            <label className="text-xs font-bold text-[var(--text-muted)] block mb-1">Horario</label>
            <DatePicker
              showTimeSelect
              showTimeSelectOnly
              timeIntervals={15}
              timeCaption="Hora"
              dateFormat="h:mm aa"
              className="w-full rounded-xl border border-[var(--bg-border)] bg-[var(--bg-input)] text-[var(--text-primary)] px-2.5 py-2 text-xs font-bold outline-none focus:border-orange-500 cursor-pointer"
              selected={horaMostrar}
              onChange={handleHoraChange}
            />
          </div>

          <div>
            <label className="text-xs font-bold text-[var(--text-muted)] block mb-1">Archivos</label>
            <label className="flex items-center justify-center w-full rounded-xl border border-[var(--bg-border)] bg-[var(--bg-surface-2)] text-[var(--text-primary)] px-2.5 py-2 text-xs font-bold cursor-pointer hover:border-orange-500 transition gap-1">
              <Files className="h-4 w-4 text-orange-500" />Adjuntar
              <input
                type="file"
                multiple
                className="hidden"
                onChange={(e) => {if (e.target.files) {setFiles(Array.from(e.target.files));}}}
              />
            </label>
          </div>
        </div>

        {files.length > 0 && (
          <div className="text-xs text-[var(--text-muted)] bg-[var(--bg-surface-2)] p-2 rounded-lg border border-[var(--bg-border)] space-y-1">
            {files.map((f, i) => (
              <div key={i} className="truncate">📄 {f.name}</div>
            ))}
          </div>
        )}

        <div>
          <label className="text-xs font-bold text-[var(--text-muted)] block mb-1">Asignar A</label>
          <select className="capitalize bg-[var(--bg-input)] border border-[var(--bg-border)] text-[var(--text-primary)] p-2 rounded-xl text-xs font-bold cursor-pointer w-full" name="asignado" onChange={handleInputChange}>
            <option key={user?.id} value={user?.id} selected>{user?.fullname}</option>
            {users.filter(u => u.id !== user?.id && u.habilitado == true).map((u) => (
              <option key={u.id} value={u.id}>{u.fullname}</option>
            ))}
          </select>
        </div>
        
        <button
          type="button"
          disabled={guardando || !clienteSeleccionado || !formRegistro.fecha || !hora || ((esInternet && !estadoInternet) || (!esInternet && !opcionTipoInstalacion))}
          onClick={submitFormularioCamarasTiene}
          className="inline-flex items-center justify-center gap-2 rounded-xl bg-orange-600 px-4 py-3 text-sm font-black text-white hover:bg-orange-700 cursor-pointer disabled:cursor-not-allowed disabled:opacity-40 shadow-lg shadow-orange-600/20 transition w-full mt-3">
          {guardando ? (
            <><Loader2 className="h-4 w-4 animate-spin" /><span>Guardando Registro...</span></>
          ) : (
            <><Save className="h-4 w-4" /><span>Guardar Registro de Cliente</span></>
          )}
        </button>

    </div>
  );
}
