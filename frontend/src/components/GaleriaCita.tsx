import { authFetch } from "../lib/api";
import { useEffect, useRef, useState } from "react";
import { CirclePlay, Download, Trash2, Upload, X, Files, FolderUp, Loader2 } from "lucide-react";

type ArchivoCita = {
  id: number;
  original: string;
  directorio: string;
};

type Props = {
  idCita: string | number;
  color: string;
};

const API_URL = import.meta.env.VITE_API_BASE_URL || "";

export default function GaleriaCita({ idCita, color }: Props) {
  const [archivos, setArchivos] = useState<ArchivoCita[]>([]);
  const [files, setFiles] = useState<File[]>([]);
  const [preview, setPreview] = useState<ArchivoCita | null>(null);
  const [subiendo, setSubiendo] = useState(false);
  const [errorSubida, setErrorSubida] = useState("");
  const [progresoSubida, setProgresoSubida] = useState({ actual: 0, total: 0 });
  const subidaEnCurso = useRef(false);

  const cargarArchivos = async () => {
    try {
      const res = await authFetch(`${API_URL}/api/citas/${idCita}/archivos`);
      const data = await res.json();

      if (res.ok) {
        setArchivos(data);
      } else {
        console.error("Error al cargar archivos:", data);
      }
    } catch (error) {
      console.error("Error de conexión cargando archivos:", error);
    }
  };

  useEffect(() => {
    cargarArchivos();
  }, [idCita]);

  const subirArchivos = async () => {
    if (files.length === 0 || subidaEnCurso.current) return;

    subidaEnCurso.current = true;
    setSubiendo(true);
    setErrorSubida("");
    setProgresoSubida({ actual: 0, total: files.length });
    let cantidadSubida = 0;

    try {
      for (let index = 0; index < files.length; index += 1) {
        const file = files[index];
        const rutaRelativa = file.webkitRelativePath || file.name;
        const formData = new FormData();
        formData.append("archivos", file, rutaRelativa);
        setProgresoSubida({ actual: index + 1, total: files.length });

        const res = await authFetch(`${API_URL}/api/citas/${idCita}/archivos`, {
          method: "POST",
          body: formData,
        });

        const esJson = res.headers.get("content-type")?.includes("application/json");
        const data = esJson ? await res.json().catch(() => null) : null;

        if (!res.ok) {
          const tamanoMb = (file.size / 1024 / 1024).toFixed(1);
          const mensaje = res.status === 413
            ? `"${rutaRelativa}" (${tamanoMb} MB) supera el limite de carga del servidor.`
            : data?.error || `No se pudo subir "${rutaRelativa}" (error ${res.status}).`;
          throw new Error(mensaje);
        }

        cantidadSubida += 1;
      }

      setFiles([]);
    } catch (error) {
      setFiles((actuales) => actuales.slice(cantidadSubida));
      setErrorSubida(error instanceof Error ? error.message : "Error al subir los archivos.");
    } finally {
      if (cantidadSubida > 0) cargarArchivos();
      subidaEnCurso.current = false;
      setSubiendo(false);
      setProgresoSubida({ actual: 0, total: 0 });
    }
  };

  const eliminarArchivo = async (idImagen: number) => {
    const confirmar = confirm("¿Seguro que deseas eliminar este archivo?");
    if (!confirmar) return;

    try {
      const res = await authFetch(`${API_URL}/api/citas/archivos/${idImagen}`, {
        method: "DELETE",
      });

      if (res.ok) {
        cargarArchivos();
      } else {
        console.error("Error al eliminar archivo:", res.status);
      }
    } catch (error) {
      console.error("Error de conexión eliminando archivo:", error);
    }
  };

  const renderFilePreview = (archivo: ArchivoCita) => {
    const fileExtension = archivo.original.split(".").pop()?.toLowerCase();

    switch (fileExtension) {
      case "pdf":
        return (
          <iframe
            src={`${API_URL}${archivo.directorio}`}
            title="Vista previa del archivo PDF"
            className="h-[min(80dvh,50rem)] w-[min(92vw,64rem)] max-w-full rounded-xl bg-white"
          />
        );
      case "jpg":
      case "jpeg":
      case "png":
      case "gif":
        return (
          <img
            src={`${API_URL}${archivo.directorio}`}
            alt={archivo.original}
            className="max-h-[calc(100dvh-2rem)] max-w-full rounded-xl object-contain"
          />
        );
      case "mp4":
      case "webm":
      case "mov":
      case "m4v":
      case "avi":
      case "mkv":
        return (
          <video
            src={`${API_URL}${archivo.directorio}`}
            controls
            autoPlay
            playsInline
            preload="metadata"
            className="max-h-[calc(100dvh-2rem)] max-w-full rounded-xl bg-black"
          >
            El navegador no puede reproducir este formato de video.
          </video>
        );
      case "doc":
      case "docx":
        return (
          <div className="text-white text-center">
            <strong>{archivo.original}</strong> (Documento Word)
          </div>
        );
      case "xlsx":
      case "xls":
        return (
          <div className="text-white text-center">
            <strong>{archivo.original}</strong> (Documento Excel)
          </div>
        );
      case "txt":
        return (
          <div className="text-white text-center">
            <strong>{archivo.original}</strong> (Archivo de texto)
          </div>
        );
      default:
        return (
          <div className="text-white text-center">
            No se puede previsualizar este archivo
          </div>
        );
    }
  }

  const renderFileIcon = (archivo: ArchivoCita) => {
    const fileExtension = archivo.original.split(".").pop()?.toLowerCase();

    switch (fileExtension) {
      case "pdf":
        return <img src="/pdf.png" alt={archivo.original} className="h-1/2 transition group-hover:scale-105" />;
      case "jpg":
      case "jpeg":
      case "png":
        return <img src={`${API_URL}${archivo.directorio}`} alt={archivo.original} className="h-full w-full object-cover transition group-hover:scale-105" />;
      case "mp4":
      case "webm":
      case "mov":
      case "m4v":
      case "avi":
      case "mkv":
        return (
          <div className="relative h-full w-full bg-black">
            <video
              src={`${API_URL}${archivo.directorio}`}
              muted
              playsInline
              preload="metadata"
              className="h-full w-full object-cover"
            />
            <div className="absolute inset-0 flex items-center justify-center bg-black/25">
              <CirclePlay className="h-9 w-9 text-white drop-shadow-lg" />
            </div>
          </div>
        );
      case "doc":
      case "gdoc":
      case "docx":
        return <img src="/word.png" alt={archivo.original} className="h-1/2 transition group-hover:scale-105" />;
      case "xlsx":
      case "xls":
        return <img src="/excel.png" alt={archivo.original} className="h-1/2 transition group-hover:scale-105" />;
      case "txt":
        return <img src="/txt-file.png" alt={archivo.original} className="h-1/2 transition group-hover:scale-105" />;
      default:
        return <img src="/unknown.png" alt={archivo.original} className="h-1/2 transition group-hover:scale-105" />;
    }
  };

  return (
    <div
      className="mt-2 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)] p-3"
      style={{ borderColor: color, boxShadow: `inset 3px 0 0 ${color}` }}>
        <h3 className="flex items-center gap-1 text-xs font-bold uppercase tracking-wide text-[var(--text-3)] m-0!">
          <Files className="h-4 w-4" />
          ARCHIVOS
        </h3>

      {files.length > 0 && (
        <div className="my-2 rounded-lg border border-orange-500/20 bg-orange-500/10 p-2 ">
          <div className="mb-2 text-xs font-semibold text-[var(--primary)]">
            {files.length} archivo(s) seleccionado(s)
          </div>

          <div className="mb-2 space-y-1">
            {files.map((file, index) => (
              <div key={index} className="truncate text-xs text-[var(--text-3)]">
                {file.webkitRelativePath || file.name}
              </div>
            ))}
          </div>

          <button
            onClick={subirArchivos}
            disabled={subiendo}
            className="inline-flex min-w-28 items-center justify-center gap-1 rounded-md bg-orange-600 px-3 py-1 text-xs font-bold text-white hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {subiendo ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                Subiendo {progresoSubida.actual}/{progresoSubida.total}
              </>
            ) : (
              <>
                <Upload className="h-3.5 w-3.5" />
                Subir archivos
              </>
            )}
          </button>
          {errorSubida && (
            <div className="mt-2 rounded-md border border-[var(--danger)] bg-[var(--danger-soft)] px-2 py-1.5 text-xs font-semibold text-[var(--danger)]">
              {errorSubida}
            </div>
          )}
        </div>
      )}

      {archivos.length === 0 ? (
        <div className="text-xs italic text-[var(--text-3)] my-2">
          No hay archivos cargados.
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 my-2">
          {archivos.map((img) => (
            <div
              key={img.id}
              className="group overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]"
            >
              <button
                type="button"
                onClick={() => setPreview(img)}
                className="h-28 w-full overflow-hidden flex justify-center items-center"
              >
                {renderFileIcon(img)}
              </button>

              <div className="flex items-center justify-between gap-1 p-2">
                <span className="truncate text-[11px] text-[var(--text-3)]">
                  {img.original}
                </span>

                <div className="flex gap-1 items-center">
                  <a
                    href={`${API_URL}${img.directorio}`}
                    download={img.original}
                    target="_blank"
                    className="rounded-md p-2 text-[var(--text-3)] hover:bg-[var(--surface-raised)] hover:text-[var(--text-1)]"
                  >
                    <Download className="h-3.5 w-3.5" />
                  </a>

                  <button
                    type="button"
                    onClick={() => eliminarArchivo(img.id)}
                    className="rounded-md p-1 text-red-400 hover:bg-red-500/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        <label className="flex cursor-pointer items-center justify-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs font-bold text-[var(--text-2)] hover:border-orange-500/40">
          <Upload className="h-3.5 w-3.5" />
          Archivos
          <input
            type="file"
            multiple
            className="hidden"
            onChange={(e) => {
              if (e.target.files) {
                setFiles(Array.from(e.target.files));
                setErrorSubida("");
              }
              e.currentTarget.value = "";
            }}
          />
        </label>

        <label className="flex cursor-pointer items-center justify-center gap-1 rounded-lg border border-[var(--primary-border)] bg-[var(--primary-soft)] px-3 py-1.5 text-xs font-bold text-[var(--primary)] hover:border-[var(--primary)]">
          <FolderUp className="h-3.5 w-3.5" />
          Carpeta
          <input
            type="file"
            multiple
            className="hidden"
            {...({ webkitdirectory: "", directory: "" } as Record<string, string>)}
            onChange={(e) => {
              if (e.target.files) {
                setFiles(Array.from(e.target.files));
                setErrorSubida("");
              }
              e.currentTarget.value = "";
            }}
          />
        </label>
      </div>

      {preview && (
        <div
          className="fixed inset-0 z-[100] flex items-center justify-center overflow-y-auto bg-black/80 p-3 backdrop-blur-sm sm:p-4"
          role="dialog"
          aria-modal="true"
          aria-label={`Vista previa de ${preview.original}`}>
          <div className="relative flex max-h-[calc(100dvh-1.5rem)] w-full max-w-5xl items-center justify-center">
            <button
              onClick={() => setPreview(null)}
              className="absolute right-2 top-2 z-10 rounded-full bg-black/70 p-2 text-white hover:bg-black"
              aria-label="Cerrar vista previa"
            >
              <X className="h-5 w-5" />
            </button>

            {renderFilePreview(preview)}
          </div>
        </div>
      )}
    </div>
  );
}
