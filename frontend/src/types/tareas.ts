export type EstadoTarea = "pendiente" | "en_curso" | "hecha" | "cancelada";
export type Prioridad = "baja" | "normal" | "alta";
export type CategoriaTarea = "general" | "internet" | "camaras";

export type Tarea = {
  origen: "tarea";
  id: number;
  titulo: string;
  notas: string | null;
  idcliente: number | null;
  cliente: string | null;
  telefono: string | null;
  direccion: string | null;
  categoria: CategoriaTarea;
  prioridad: Prioridad;
  estado: EstadoTarea;
  asignado: number | null;
  asignado_nombre: string | null;
  creador: number | null;
  creador_nombre: string | null;
  fecha_limite: string | null; // "YYYY-MM-DD"
  hora: string | null; // "HH:MM"
  completada_en: string | null; // "YYYY-MM-DD HH:MM"
};

export type Asignable = { id: number; fullname: string; rol: string };
