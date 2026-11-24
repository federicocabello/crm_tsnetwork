import { authFetch } from "../lib/api";
import { useEffect, useState } from "react";
import {
  X,
  Plus,
  Save,
  Download,
  Trash2,
  PackageSearch,
  FileText,
  PencilRuler,
  ListChecks,
  StickyNote,
  Clock,
  Calendar,
  Edit3,
  History,
  Sparkles,
} from "lucide-react";
import CanvasDibujo from "./CanvasDibujo";
import FirmaModal, { type OptinData } from "./FirmaModal";

interface ClienteInspeccionInfo {
  nombre: string;
  direccion: string;
  telefono: string;
}

interface HojaInspeccionProps {
  idCita: number;
  idHoja?: number | null; // ID de la cotización (para pre-cargar artículos)
  cliente?: ClienteInspeccionInfo | null;
  onClose: () => void;
  onSaved: () => void;
}

interface Producto {
  id: number;
  descrip: string;
  stock: number;
  precio: number;
  categoria: "internet" | "camaras" | "ambos";
}

type FiltroCategoria = "todos" | "internet" | "camaras";

const categoriaDesdeCita = (tipo: string): Exclude<FiltroCategoria, "todos"> =>
  tipo.trim().toLowerCase().startsWith("internet") ? "internet" : "camaras";

interface InspeccionItem {
  id?: number;
  producto_id: number;
  producto_descrip: string;
  producto_stock: number;
  cantidad: number;
  detalle: string;
}

interface NotaEntry {
  id: number;
  timestamp?: string;
  contenido: string;
}

const formatTimestamp = () => {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  const day = pad(now.getDate());
  const month = pad(now.getMonth() + 1);
  const year = now.getFullYear();
  const hours = pad(now.getHours());
  const minutes = pad(now.getMinutes());
  return `[${day}/${month}/${year} ${hours}:${minutes}]`;
};

const appendNewNote = (existingNotes: string, newText: string): string => {
  const trimmedNew = newText.trim();
  if (!trimmedNew) return (existingNotes || "").trim();

  const timestamp = formatTimestamp();
  const formattedNewEntry = `${timestamp}\n${trimmedNew}`;

  const trimmedExisting = (existingNotes || "").trim();
  if (!trimmedExisting) {
    return formattedNewEntry;
  }
  return `${trimmedExisting}\n\n---\n\n${formattedNewEntry}`;
};

const parseNotesHistory = (rawNotes: string): NotaEntry[] => {
  if (!rawNotes || !rawNotes.trim()) return [];
  const chunks = rawNotes
    .split(/\n\s*---\s*\n/)
    .map((c) => c.trim())
    .filter(Boolean);
  return chunks.map((chunk, idx) => {
    const match = chunk.match(
      /^(\[\d{1,2}\/\d{1,2}\/\d{4}[^\]]*\])\s*\n?([\s\S]*)$/,
    );
    if (match) {
      return {
        id: idx,
        timestamp: match[1],
        contenido: match[2].trim(),
      };
    }
    return {
      id: idx,
      contenido: chunk,
    };
  });
};

export default function HojaInspeccion({
  idCita,
  idHoja,
  cliente,
  onClose,
  onSaved,
}: HojaInspeccionProps) {
  const API_URL = import.meta.env.VITE_API_BASE_URL || "";
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [productos, setProductos] = useState<Producto[]>([]);
  const [filtroCategoria, setFiltroCategoria] =
    useState<FiltroCategoria>("todos");
  const [items, setItems] = useState<InspeccionItem[]>([]);
  const [cargadoDeCotizacion, setCargadoDeCotizacion] = useState(false);

  const [selectedProducto, setSelectedProducto] = useState<number | "">("");
  const [cantidad, setCantidad] = useState<number>(1);
  const [detalle, setDetalle] = useState<string>("");

  const [notas, setNotas] = useState<string>("");
  const [nuevaNota, setNuevaNota] = useState<string>("");
  const [modoEdicionCompleta, setModoEdicionCompleta] =
    useState<boolean>(false);

  const [activeTab, setActiveTab] = useState<"materiales" | "dibujo" | "notas">(
    "materiales",
  );
  const [dibujoFile, setDibujoFile] = useState<File | null>(null);
  const [dibujoUrl, setDibujoUrl] = useState<string | null>(null);
  const [mapaEliminado, setMapaEliminado] = useState(false);
  const [firmaUrl, setFirmaUrl] = useState<string | null>(null);
  const [firmaFotoUrl, setFirmaFotoUrl] = useState<string | null>(null);
  const [showFirmaModal, setShowFirmaModal] = useState(false);
  const [showFotoModal, setShowFotoModal] = useState(false);

  // La firma es inmutable, pero la hoja siempre se puede editar
  const bloqueada = false;

  useEffect(() => {
    const fetchData = async () => {
      try {
        // Carga productos del stock
        const resProductos = await authFetch(`${API_URL}/api/productos`);
        if (resProductos.ok) {
          const dataProductos = await resProductos.json();
          setProductos(dataProductos);
        }
      } catch (error) {
        console.error("Error al cargar productos:", error);
      }

      // Intenta cargar inspección guardada (aislado para no bloquear carga de cotización)
      let inspeccionTieneItems = false;
      try {
        setLoading(true);
        const resInspeccion = await authFetch(
          `${API_URL}/api/inspeccion/${idCita}`,
        );
        if (resInspeccion.ok) {
          const dataInspeccion = await resInspeccion.json();
          if (dataInspeccion.cita_tipo) {
            setFiltroCategoria(categoriaDesdeCita(dataInspeccion.cita_tipo));
          }
          if (dataInspeccion.dibujo) {
            setDibujoUrl(API_URL + dataInspeccion.dibujo);
          }
          if (dataInspeccion.firma) {
            setFirmaUrl(API_URL + dataInspeccion.firma);
          }
          if (dataInspeccion.firma_foto_instalacion) {
            setFirmaFotoUrl(API_URL + dataInspeccion.firma_foto_instalacion);
          } else {
            setFirmaFotoUrl(null);
          }
          if (dataInspeccion.notas) {
            setNotas(dataInspeccion.notas);
          }
          if (dataInspeccion.items && dataInspeccion.items.length > 0) {
            // Tiene items guardados en la inspección → úsalos y no cargar cotización
            setItems(dataInspeccion.items);
            inspeccionTieneItems = true;
          }
        }
      } catch (error) {
        console.error("Error al cargar inspección:", error);
      }

      // No hay items en inspección → pre-cargar desde la cotización si existe
      if (!inspeccionTieneItems && idHoja) {
        try {
          const resCotizacion = await authFetch(
            `${API_URL}/api/cotizacion/${idHoja}`,
          );
          if (resCotizacion.ok) {
            const dataCotizacion = await resCotizacion.json();
            if (dataCotizacion.cita_tipo) {
              setFiltroCategoria(categoriaDesdeCita(dataCotizacion.cita_tipo));
            }
            if (dataCotizacion.firma_foto_instalacion) {
              setFirmaFotoUrl(API_URL + dataCotizacion.firma_foto_instalacion);
            }
            if (
              dataCotizacion.productos &&
              dataCotizacion.productos.length > 0
            ) {
              // Mapear artículos de cotización al formato de inspección
              const itemsDeCotizacion: InspeccionItem[] =
                dataCotizacion.productos.map((p: any) => ({
                  producto_id: p.id,
                  producto_descrip: p.descrip,
                  producto_stock: 0,
                  cantidad: Math.ceil(p.cantidad) || 1,
                  detalle: "",
                }));
              setItems(itemsDeCotizacion);
              setCargadoDeCotizacion(true);
            } else {
              console.warn("La cotización no tiene productos:", dataCotizacion);
            }
          } else {
            console.error(
              "Error al obtener cotización, status:",
              resCotizacion.status,
            );
          }
        } catch (error) {
          console.error("Error al cargar cotización:", error);
        }
      }

      setLoading(false);
    };

    fetchData();
  }, [idCita, idHoja, API_URL]);

  const handleAddItem = () => {
    if (!selectedProducto || cantidad <= 0) return;

    const producto = productos.find((p) => p.id === Number(selectedProducto));
    if (!producto) return;

    const existingIndex = items.findIndex((i) => i.producto_id === producto.id);
    if (existingIndex >= 0) {
      const newItems = [...items];
      newItems[existingIndex].cantidad += cantidad;
      if (detalle) {
        newItems[existingIndex].detalle = newItems[existingIndex].detalle
          ? newItems[existingIndex].detalle + " | " + detalle
          : detalle;
      }
      setItems(newItems);
    } else {
      setItems([
        ...items,
        {
          producto_id: producto.id,
          producto_descrip: producto.descrip,
          producto_stock: producto.stock,
          cantidad,
          detalle,
        },
      ]);
    }

    setCargadoDeCotizacion(false);
    setSelectedProducto("");
    setCantidad(1);
    setDetalle("");
  };

  const productosFiltrados = productos.filter(
    (producto) =>
      filtroCategoria === "todos" ||
      producto.categoria === "ambos" ||
      producto.categoria === filtroCategoria,
  );

  const handleRemoveItem = (index: number) => {
    const newItems = [...items];
    newItems.splice(index, 1);
    setItems(newItems);
    setCargadoDeCotizacion(false);
  };

  const handleUpdateItem = (index: number, field: Partial<InspeccionItem>) => {
    const newItems = [...items];
    newItems[index] = { ...newItems[index], ...field };
    setItems(newItems);
    setCargadoDeCotizacion(false);
  };

  // Guarda materiales, notas y dibujo sin requerir firma
  const handleSaveWithoutFirma = async () => {
    setSaving(true);
    try {
      const notasFinal = appendNewNote(notas, nuevaNota);
      const formData = new FormData();
      formData.append("items", JSON.stringify(items));
      formData.append("notas", notasFinal);
      if (dibujoFile) {
        formData.append("dibujo", dibujoFile);
      } else if (mapaEliminado || !dibujoUrl) {
        formData.append("eliminar_dibujo", "true");
      }

      const res = await authFetch(`${API_URL}/api/inspeccion/${idCita}`, {
        method: "POST",
        body: formData,
      });

      if (res.ok) {
        setNotas(notasFinal);
        setNuevaNota("");
        onSaved();
        alert("Cambios guardados correctamente");
      } else {
        alert("Error al guardar la hoja de inspección");
      }
    } catch (error) {
      console.error("Error al guardar:", error);
      alert("Error de conexión al guardar la hoja de inspección");
    } finally {
      setSaving(false);
    }
  };

  // La firma del cliente es independiente del mapa. Si la hoja ya fue firmada,
  // el boton solo guarda los cambios porque la firma no se puede reemplazar.
  const handleSave = () => {
    if (firmaUrl) {
      handleSaveWithoutFirma();
    } else {
      setShowFirmaModal(true);
    }
  };

  // Se ejecuta después de que el cliente firma
  const handleSaveWithFirma = async (
    firmaBlob: Blob,
    fotoFile?: File,
    optinData?: OptinData,
  ) => {
    setShowFirmaModal(false);
    setSaving(true);
    try {
      const notasFinal = appendNewNote(notas, nuevaNota);
      const formData = new FormData();
      formData.append("items", JSON.stringify(items));
      formData.append("notas", notasFinal);
      if (dibujoFile) {
        formData.append("dibujo", dibujoFile);
      } else if (mapaEliminado || !dibujoUrl) {
        formData.append("eliminar_dibujo", "true");
      }
      // Adjuntar la firma como archivo PNG (solo se guarda si no existe ya)
      const firmaFile = new File([firmaBlob], "firma.png", {
        type: "image/png",
      });
      formData.append("firma", firmaFile);
      if (fotoFile) {
        formData.append("firma_foto", fotoFile);
      }
      if (optinData) {
        formData.append("optin_name", optinData.nombre);
        formData.append("optin_phone", optinData.telefono);
        formData.append("optin_service", optinData.service ? "1" : "0");
        formData.append("optin_promo", optinData.promo ? "1" : "0");
      }

      const res = await authFetch(`${API_URL}/api/inspeccion/${idCita}`, {
        method: "POST",
        body: formData,
      });

      if (res.ok) {
        setNotas(notasFinal);
        setNuevaNota("");
        onSaved();
        onClose();
      } else {
        alert("Error al guardar la hoja de inspección");
      }
    } catch (error) {
      console.error("Error al guardar:", error);
      alert("Error de conexión al guardar la hoja de inspección");
    } finally {
      setSaving(false);
    }
  };

  const puedeDescargarPdf = Boolean(items.length > 0);
  const fotoClienteDownloadName = `foto_cliente_cita_${idCita}.jpg`;

  const escapePdfHtml = (value: string | number) =>
    String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");

  const normalizePdfProductName = (value: string) =>
    value
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toUpperCase()
      .replace(/[^A-Z0-9]/g, "");

  const hiddenPdfProductNames = new Set([
    "MANODEOBRA",
    "DIADETRABAJO",
    "DIADETRABAJOCAYUDANTE",
    "DISTANCIA",
  ]);

  const shouldHideProductInPdf = (productName: string) =>
    hiddenPdfProductNames.has(normalizePdfProductName(productName));
  const handleDownloadPdf = () => {
    if (items.length === 0) {
      alert("Para descargar el PDF, la hoja debe tener al menos un producto.");
      return;
    }

    const mapaSection =
      dibujoUrl && dibujoUrl.trim() !== ""
        ? `<section class="section avoid-break">
              <h2>Mapa / imagen de instalaci&oacute;n</h2>
              <div class="mapa"><img src="${escapePdfHtml(dibujoUrl)}" /></div>
            </section>`
        : "";

    const rows = items
      .filter((item) => !shouldHideProductInPdf(item.producto_descrip))
      .map(
        (item, index) =>
          `<tr>` +
          `<td class="idx">${escapePdfHtml(index + 1)}</td>` +
          `<td class="product">${escapePdfHtml(item.producto_descrip)}</td>` +
          `<td class="qty">${escapePdfHtml(item.cantidad)}</td>` +
          `<td class="detail">${escapePdfHtml(item.detalle || "-")}</td>` +
          `</tr>`,
      )
      .join("");
    const clientePdf = {
      nombre: cliente?.nombre?.trim() || "No disponible",
      direccion: cliente?.direccion?.trim() || "No disponible",
      telefono: cliente?.telefono?.trim() || "No disponible",
    };
    const logoUrl = new URL("/logo_tsnetwork.png", window.location.origin).href;
    const fechaEmision = new Date().toLocaleDateString("es-ES", {
      year: "numeric",
      month: "long",
      day: "numeric",
    });

    const printWindow = window.open("", "_blank", "width=900,height=1100");
    if (printWindow === null) {
      alert("No se pudo abrir la ventana para generar el PDF.");
      return;
    }

    const html = `
      <html>
        <head>
          <title>Hoja de Inspecci&oacute;n ${escapePdfHtml(idCita)}</title>
          <style>
            @page { size: letter; margin: 14mm; }
            * { box-sizing: border-box; }
            body {
              margin: 0;
              padding: 0;
              font-family: Arial, Helvetica, sans-serif;
              color: #111827;
              background: #ffffff;
              font-size: 12px;
              line-height: 1.35;
            }
            .page { position: relative; }
            .header {
              display: flex;
              align-items: center;
              justify-content: space-between;
              border-bottom: 2px solid #111827;
              padding-bottom: 12px;
              margin-bottom: 18px;
            }
            .brand { display: flex; align-items: center; gap: 12px; }
            .logo { width: 128px; max-height: 56px; object-fit: contain; }
            .brand-fallback {
              display: none;
              font-size: 18px;
              font-weight: 900;
              letter-spacing: .4px;
              color: #111827;
            }
            .doc-meta { text-align: right; color: #4b5563; font-size: 11px; }
            .doc-meta strong {
              display: block;
              color: #111827;
              font-size: 16px;
              text-transform: uppercase;
              letter-spacing: .08em;
            }
            h1 {
              font-size: 24px;
              line-height: 1.05;
              margin: 0 0 14px;
              text-transform: uppercase;
              letter-spacing: .05em;
              color: #111827;
            }
            h2 {
              font-size: 13px;
              margin: 0 0 10px;
              text-transform: uppercase;
              letter-spacing: .08em;
              color: #111827;
            }
            .client-card {
              display: grid;
              grid-template-columns: 1.2fr 1.5fr .8fr;
              gap: 12px;
              margin: 0 0 20px;
              border: 1px solid #d1d5db;
              border-left: 5px solid #f97316;
              background: #f9fafb;
              padding: 14px;
            }
            .client-field span {
              display: block;
              font-size: 10px;
              text-transform: uppercase;
              letter-spacing: .08em;
              color: #6b7280;
              margin-bottom: 4px;
            }
            .client-field strong {
              display: block;
              font-size: 13px;
              color: #111827;
              overflow-wrap: anywhere;
            }
            .section { margin-top: 18px; break-inside: avoid; }
            table { width: 100%; border-collapse: collapse; border: 1px solid #d1d5db; }
            thead { display: table-header-group; }
            tr { break-inside: avoid; }
            th {
              background: #111827;
              color: #ffffff;
              font-size: 10px;
              text-transform: uppercase;
              letter-spacing: .08em;
              padding: 9px 10px;
              text-align: left;
            }
            td { border-top: 1px solid #e5e7eb; padding: 9px 10px; vertical-align: top; }
            tbody tr:nth-child(even) { background: #f9fafb; }
            .idx { width: 36px; text-align: center; color: #6b7280; }
            .qty { width: 90px; text-align: center; font-weight: 800; color: #111827; }
            .product { font-weight: 700; color: #111827; }
            .detail { width: 180px; color: #4b5563; }
            .mapa {
              border: 1px solid #d1d5db;
              background: #f9fafb;
              padding: 10px;
              break-inside: avoid;
            }
            .mapa img {
              display: block;
              width: 100%;
              max-height: 520px;
              object-fit: contain;
              background: #ffffff;
              border: 1px solid #e5e7eb;
            }
            .final-signature {
              margin-top: 28px;
              padding-top: 18px;
              border-top: 1px solid #d1d5db;
              break-inside: avoid;
              page-break-inside: avoid;
            }
            .signature-layout {
              display: flex;
              justify-content: flex-end;
            }
            .signature-box { text-align: center; min-width: 280px; }
            .signature-box img {
              display: block;
              width: 260px;
              max-height: 82px;
              object-fit: contain;
              margin: 0 auto 6px;
            }
            .signature-line {
              border-top: 1px solid #111827;
              padding-top: 4px;
              font-size: 10px;
              text-transform: uppercase;
              letter-spacing: .08em;
              color: #374151;
            }
            .warranty-box {
              border: 2px solid #f97316;
              background-color: #fff7ed;
              padding: 16px;
              border-radius: 8px;
              margin-top: 25px;
              font-size: 11px;
              line-height: 1.5;
              break-inside: avoid;
            }
            .warranty-box h3 {
              color: #c2410c;
              margin: 0 0 10px 0;
              font-size: 13px;
              text-transform: uppercase;
              font-weight: 800;
              text-align: center;
              letter-spacing: 0.05em;
              border-bottom: 1px solid #fdba74;
              padding-bottom: 8px;
            }
            .avoid-break { break-inside: avoid; }
          </style>
        </head>
        <body>

          <main class="page">
            <header class="header">
              <div class="brand">
                <img class="logo" src="${escapePdfHtml(logoUrl)}" onerror="this.style.display='none';this.nextElementSibling.style.display='block';" />
                <div class="brand-fallback">TS Network</div>
              </div>
              <div class="doc-meta">
                <strong>Hoja de inspecci&oacute;n</strong>
                Cita #${escapePdfHtml(idCita)}<br/>
                Fecha: ${fechaEmision}
              </div>
            </header>

            <h1>Hoja de inspecci&oacute;n</h1>
            <section class="client-card">
              <div class="client-field">
                <span>Cliente</span>
                <strong>${escapePdfHtml(clientePdf.nombre)}</strong>
              </div>
              <div class="client-field">
                <span>Direcci&oacute;n</span>
                <strong>${escapePdfHtml(clientePdf.direccion)}</strong>
              </div>
              <div class="client-field">
                <span>Tel&eacute;fono</span>
                <strong>${escapePdfHtml(clientePdf.telefono)}</strong>
              </div>
            </section>

            <section class="section">
              <h2>Materiales requeridos</h2>
              <table>
                <thead>
                  <tr>
                    <th class="idx">#</th>
                    <th>Material</th>
                    <th class="qty">Cantidad</th>
                    <th>Detalle</th>
                  </tr>
                </thead>
                <tbody>${rows}</tbody>
              </table>
            </section>

            ${mapaSection}

            <section class="warranty-box">
              <h3>T&eacute;rminos, Condiciones y Garant&iacute;a</h3>
              <p style="margin-top:0;margin-bottom:12px;text-align:center;font-size:12px;">
                <strong style="color:#b91c1c;text-transform:uppercase;">En caso de que el cliente no cumpla con los pagos tenemos derecho a retirar los equipos instalados.</strong>
              </p>
              <strong>Resumen de T&eacute;rminos y Condiciones:</strong>
              <ul style="margin:5px 0 10px 0;padding-left:20px;">
                <li>Al utilizar nuestros servicios usted acepta los t&eacute;rminos y condiciones de TS Network.</li>
                <li>El equipo de c&aacute;maras pasa a ser del cliente una vez que termina de pagar el trabajo en su totalidad.</li>
                <li>El cliente no puede alterar o cambiar los accesos al equipo ni resetear hasta que no quede saldado el total de la deuda.</li>
                <li>Los t&eacute;rminos y condiciones pueden cambiar y es obligaci&oacute;n del cliente revisar peri&oacute;dicamente la p&aacute;gina para informarse sobre estos cambios.</li>
              </ul>
              <strong>T&eacute;rminos de Garant&iacute;a:</strong>
              <ul style="margin:5px 0 0 0;padding-left:20px;">
                <li>La garant&iacute;a <strong>NO CUBRE</strong>: Equipos con golpes o da&ntilde;os f&iacute;sicos, cables da&ntilde;ados por causas externas ni fallas provocadas por variaciones o subidas de tensi&oacute;n el&eacute;ctrica.</li>
                <li><strong>Garant&iacute;a por 6 meses</strong> (falla atribuible &uacute;nicamente a problema de equipo).</li>
              </ul>
            </section>

            ${
              firmaUrl
                ? `
            <section class="final-signature">
              <div style="font-size: 10px; color: #374151; line-height: 1.4; margin-bottom: 12px; background: #f9fafb; border: 1px solid #d1d5db; padding: 8px 10px; border-radius: 4px;">
                <strong>Aceptaci&oacute;n del Cliente:</strong> Al firmar este documento y utilizar nuestros servicios, el cliente declara que acepta los t&eacute;rminos y condiciones de TS Network, reconociendo que el equipo de c&aacute;maras pasa a ser de su propiedad una vez que termina de pagar el trabajo en su totalidad, que no puede alterar accesos ni resetear el equipo hasta saldar el total de la deuda, y que es obligaci&oacute;n del cliente revisar peri&oacute;dicamente la p&aacute;gina para informarse sobre cambios en los t&eacute;rminos y condiciones.
              </div>
              <h2>Firma de conformidad</h2>
              <div class="signature-layout">
                <div class="signature-box">
                  <img src="${escapePdfHtml(firmaUrl)}" />
                  <div class="signature-line">Firma del cliente</div>
                </div>
              </div>
            </section>`
                : ""
            }
          </main>
          <script>setTimeout(function(){window.focus();window.print();},600);</script>
        </body>
      </html>`;

    printWindow.document.write(html);
    printWindow.document.close();
  };
  return (
    <>
      {showFirmaModal && (
        <FirmaModal
          onConfirm={handleSaveWithFirma}
          onCancel={() => setShowFirmaModal(false)}
          cliente={cliente}
        />
      )}
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-0 backdrop-blur-sm sm:p-4">
        <div className="flex h-[100dvh] w-full flex-col overflow-hidden border border-white/10 bg-zinc-900 shadow-2xl sm:h-[95dvh] sm:max-w-4xl sm:rounded-2xl">
          {/* Header */}
          <div className="bg-zinc-800 px-4 py-3 border-b border-white/10 flex justify-between items-center shrink-0">
            <div className="flex items-center gap-2.5">
              <div className="bg-blue-500/20 p-1.5 rounded-lg border border-blue-500/30 shrink-0">
                <PackageSearch className="w-4 h-4 text-blue-400" />
              </div>
              <div>
                <h2 className="text-base font-bold text-white leading-tight">
                  Hoja de Inspección
                </h2>
                <p className="text-xs text-white/50">
                  {firmaUrl
                    ? "Hoja firmada · Editable"
                    : "Materiales para la instalación"}
                </p>
              </div>
            </div>
            <button
              onClick={onClose}
              className="p-1.5 hover:bg-white/10 rounded-xl transition-colors text-white/60 hover:text-white shrink-0">
              <X className="w-5 h-5" />
            </button>
          </div>

          {/* Banner informativo cuando tiene firma */}
          {firmaUrl && (
            <div className="bg-emerald-500/10 border-b border-emerald-500/30 px-4 py-2 flex items-center gap-2 shrink-0">
              <span className="text-emerald-400 text-xs font-bold uppercase tracking-wider">
                ✅ Hoja firmada
              </span>
              <span className="text-emerald-400/60 text-xs">
                Puedes modificar materiales, mapa y notas. La firma no se puede
                cambiar.
              </span>
            </div>
          )}

          {/* Content */}
          <div className="flex-1 flex flex-col min-h-0">
            {/* Tabs */}
            <div className="flex items-center gap-2 px-4 py-2 bg-zinc-900 border-b border-white/10 shrink-0">
              <button
                onClick={() => setActiveTab("materiales")}
                className={`flex-1 flex items-center justify-center gap-2 py-2 rounded-xl text-sm font-bold transition-colors ${
                  activeTab === "materiales"
                    ? "bg-white/10 text-white"
                    : "text-white/40 hover:bg-white/5 hover:text-white/80"
                }`}>
                <ListChecks className="w-4 h-4" />
                Materiales
              </button>
              <button
                onClick={() => setActiveTab("dibujo")}
                className={`flex-1 flex items-center justify-center gap-2 py-2 rounded-xl text-sm font-bold transition-colors ${
                  activeTab === "dibujo"
                    ? "bg-white/10 text-white"
                    : "text-white/40 hover:bg-white/5 hover:text-white/80"
                }`}>
                <PencilRuler className="w-4 h-4" />
                Mapa
              </button>
              <button
                onClick={() => setActiveTab("notas")}
                className={`flex-1 flex items-center justify-center gap-2 py-2 rounded-xl text-sm font-bold transition-colors ${
                  activeTab === "notas"
                    ? "bg-white/10 text-white"
                    : "text-white/40 hover:bg-white/5 hover:text-white/80"
                }`}>
                <StickyNote className="w-4 h-4" />
                Notas
                {notas.trim() && (
                  <span className="ml-1 h-2 w-2 rounded-full bg-orange-400 shrink-0" />
                )}
              </button>
            </div>

            {loading ? (
              <div className="flex justify-center items-center py-16">
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-orange-500"></div>
              </div>
            ) : activeTab === "materiales" ? (
              <div className="flex-1 flex flex-col md:flex-row min-h-0 overflow-hidden">
                {/* Panel Izquierdo: Formulario de Agregar Material */}
                {!bloqueada && (
                  <div className="w-full md:w-[320px] lg:w-[360px] shrink-0 border-b md:border-b-0 md:border-r border-white/10 p-4 bg-zinc-950/40 flex flex-col gap-3 overflow-y-auto">
                    <p className="text-xs font-bold text-white/40 uppercase tracking-wider">
                      Agregar material
                    </p>
                    <div className="flex gap-1">
                      {(
                        ["internet", "camaras", "todos"] as FiltroCategoria[]
                      ).map((categoria) => (
                        <button
                          key={categoria}
                          type="button"
                          onClick={() => {
                            setFiltroCategoria(categoria);
                            setSelectedProducto("");
                          }}
                          className={`rounded-lg px-2.5 py-1 text-xs font-semibold capitalize ${
                            filtroCategoria === categoria
                              ? "bg-orange-500 text-white"
                              : "bg-zinc-800 text-white/60 hover:text-white"
                          }`}>
                          {categoria === "camaras" ? "Cámaras" : categoria}
                        </button>
                      ))}
                    </div>

                    {/* Producto selector */}
                    <div>
                      <label className="block text-xs font-semibold text-white/60 mb-1">
                        Producto
                      </label>
                      <select
                        value={selectedProducto}
                        onChange={(e) =>
                          setSelectedProducto(
                            e.target.value ? Number(e.target.value) : "",
                          )
                        }
                        className="w-full bg-zinc-900 border border-white/10 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-orange-500/50">
                        <option value="">Selecciona un producto...</option>
                        {productosFiltrados.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.descrip} — Stock: {p.stock}
                          </option>
                        ))}
                      </select>
                    </div>

                    {/* Cantidad + Detalle en fila */}
                    <div className="flex gap-2">
                      <div className="w-20 shrink-0">
                        <label className="block text-xs font-semibold text-white/60 mb-1">
                          Cant.
                        </label>
                        <input
                          type="number"
                          min="1"
                          value={cantidad}
                          onChange={(e) => setCantidad(Number(e.target.value))}
                          className="w-full bg-zinc-900 border border-white/10 rounded-xl px-2 py-2 text-xs text-white focus:outline-none focus:border-orange-500/50 text-center"
                        />
                      </div>
                      <div className="flex-1">
                        <label className="block text-xs font-semibold text-white/60 mb-1">
                          Detalle (opcional)
                        </label>
                        <input
                          type="text"
                          value={detalle}
                          onChange={(e) => setDetalle(e.target.value)}
                          onKeyDown={(e) =>
                            e.key === "Enter" && handleAddItem()
                          }
                          placeholder="Color, largo, etc."
                          className="w-full bg-zinc-900 border border-white/10 rounded-xl px-3 py-2 text-xs text-white focus:outline-none focus:border-orange-500/50"
                        />
                      </div>
                    </div>

                    <button
                      onClick={handleAddItem}
                      disabled={!selectedProducto || cantidad <= 0}
                      className="w-full bg-blue-600 hover:bg-blue-500 active:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed text-white py-2 rounded-xl text-xs font-bold flex items-center justify-center gap-2 transition-colors mt-1">
                      <Plus className="w-4 h-4" />
                      Agregar material
                    </button>
                  </div>
                )}

                {/* Panel Derecho: Lista de Materiales */}
                <div className="flex-1 flex flex-col min-h-0 p-4 bg-zinc-900/40 overflow-hidden">
                  <div className="flex items-center justify-between mb-3 shrink-0">
                    <div className="flex items-center gap-2">
                      <p className="text-xs font-bold text-white/70 uppercase tracking-wider">
                        Lista de materiales
                      </p>
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold bg-orange-500/20 text-orange-400 border border-orange-500/30">
                        {items.length} {items.length === 1 ? "ítem" : "ítems"}
                      </span>
                    </div>
                    {cargadoDeCotizacion && (
                      <span className="flex items-center gap-1 text-xs text-amber-400 bg-amber-400/10 border border-amber-400/20 rounded-full px-2 py-0.5">
                        <FileText className="w-3 h-3" />
                        Pre-cargado desde cotización
                      </span>
                    )}
                  </div>

                  {items.length === 0 ? (
                    <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-white/30 border border-dashed border-white/10 rounded-2xl bg-zinc-950/20">
                      <PackageSearch className="w-12 h-12 mb-3 opacity-30 text-orange-400" />
                      <p className="text-sm font-semibold text-white/60">
                        No hay materiales agregados
                      </p>
                      <p className="text-xs text-white/40 mt-1 max-w-xs">
                        Selecciona un producto del panel izquierdo y presiona
                        "Agregar material" para incluirlo en la hoja de
                        inspección.
                      </p>
                    </div>
                  ) : (
                    <div className="flex-1 overflow-y-auto pr-1 flex flex-col gap-2 min-h-0">
                      {items.map((item, index) => (
                        <div
                          key={`${item.producto_id}-${index}`}
                          className="grid grid-cols-[72px_1fr_auto] gap-2.5 bg-zinc-800/70 border border-white/10 rounded-xl p-2.5 shrink-0 items-center hover:border-white/20 transition-colors">
                          <div>
                            <label className="block text-[9px] font-bold text-white/40 uppercase mb-1">
                              Cant.
                            </label>
                            {bloqueada ? (
                              <div className="bg-orange-500/15 border border-orange-500/30 rounded-lg px-2 py-1.5 text-center text-orange-300 font-bold text-xs">
                                {item.cantidad}
                              </div>
                            ) : (
                              <input
                                type="number"
                                min="1"
                                value={item.cantidad}
                                onChange={(e) =>
                                  handleUpdateItem(index, {
                                    cantidad: Number(e.target.value),
                                  })
                                }
                                className="w-full bg-zinc-950 border border-white/10 rounded-lg px-2 py-1.5 text-xs text-white text-center focus:outline-none focus:border-orange-500/50 font-bold"
                              />
                            )}
                          </div>

                          <div className="min-w-0">
                            <p className="text-white font-semibold text-xs leading-snug mb-1.5">
                              {item.producto_descrip}
                            </p>
                            {bloqueada ? (
                              item.detalle && (
                                <p className="text-white/50 text-[11px] italic">
                                  {item.detalle}
                                </p>
                              )
                            ) : (
                              <input
                                type="text"
                                value={item.detalle}
                                maxLength={255}
                                onChange={(e) =>
                                  handleUpdateItem(index, {
                                    detalle: e.target.value,
                                  })
                                }
                                placeholder="Detalle (opcional)"
                                className="w-full bg-zinc-950 border border-white/10 rounded-lg px-2.5 py-1 text-[11px] text-white focus:outline-none focus:border-orange-500/50"
                              />
                            )}
                          </div>

                          {!bloqueada && (
                            <button
                              onClick={() => handleRemoveItem(index)}
                              className="self-center p-2 hover:bg-red-500/20 text-white/30 hover:text-red-400 rounded-lg transition-colors cursor-pointer"
                              title="Eliminar material">
                              <Trash2 className="w-4 h-4" />
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : activeTab === "dibujo" ? (
              /* Dibujo Tab */
              <CanvasDibujo
                initialImage={dibujoUrl}
                onImageChange={(file) => {
                  setDibujoFile(file);
                  if (!file) {
                    setDibujoUrl(null);
                    setMapaEliminado(true);
                  } else {
                    // Convert to data URL so the PDF can use it even before saving
                    const reader = new FileReader();
                    reader.onload = (e) => {
                      const result = e.target?.result;
                      if (typeof result === "string") {
                        setDibujoUrl(result);
                        setMapaEliminado(false);
                      }
                    };
                    reader.readAsDataURL(file);
                  }
                }}
                readOnly={false}
              />
            ) : (
              /* Notas Tab */
              <div className="flex-1 flex flex-col p-4 md:p-5 min-h-0 bg-zinc-900/30 overflow-hidden">
                {/* Header con título y switch de modo */}
                <div className="flex items-center justify-between mb-3 shrink-0">
                  <div className="flex items-center gap-2">
                    <p className="text-xs font-bold text-white/70 uppercase tracking-wider flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5 text-orange-400" />
                      Historial y Registro de Notas
                    </p>
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold bg-orange-500/20 text-orange-400 border border-orange-500/30">
                      {parseNotesHistory(notas).length}{" "}
                      {parseNotesHistory(notas).length === 1 ? "nota" : "notas"}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setModoEdicionCompleta(!modoEdicionCompleta)}
                    className="flex items-center gap-1.5 text-xs text-white/60 hover:text-white bg-zinc-800 hover:bg-zinc-700 px-2.5 py-1 rounded-lg border border-white/10 transition-colors">
                    <Edit3 className="w-3.5 h-3.5 text-orange-400" />
                    {modoEdicionCompleta
                      ? "Volver a vista organizada"
                      : "Editar historial completo"}
                  </button>
                </div>

                {modoEdicionCompleta ? (
                  /* Modo edición libre / corrección de historial */
                  <div className="flex-1 flex flex-col min-h-0 gap-2">
                    <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-2.5 text-xs text-amber-300/90 flex items-center gap-2">
                      <Sparkles className="w-4 h-4 shrink-0 text-amber-400" />
                      <span>
                        Modo de edición directa. Puedes modificar o corregir el
                        texto completo del historial. Cada nota se separa con{" "}
                        <code>---</code>.
                      </span>
                    </div>
                    <textarea
                      value={notas}
                      onChange={(e) => setNotas(e.target.value)}
                      placeholder="Historial completo de notas..."
                      className="flex-1 w-full bg-zinc-950 border border-white/10 rounded-xl px-4 py-3 text-xs md:text-sm text-white placeholder:text-white/20 focus:outline-none focus:border-orange-500/50 resize-none font-mono leading-relaxed"
                    />
                  </div>
                ) : (
                  /* Modo regular: Historial arriba/scrollable + Formulario para nueva nota */
                  <div className="flex-1 flex flex-col md:flex-row gap-4 min-h-0 overflow-hidden">
                    {/* Historial de Notas previas */}
                    <div className="flex-1 flex flex-col min-h-0 bg-zinc-950/40 border border-white/10 rounded-xl p-3 overflow-hidden">
                      <div className="flex items-center justify-between pb-2 mb-2 border-b border-white/5 shrink-0">
                        <span className="text-[11px] font-bold text-white/50 uppercase tracking-wider flex items-center gap-1.5">
                          <History className="w-3.5 h-3.5 text-zinc-400" />
                          Notas anteriores
                        </span>
                      </div>

                      {parseNotesHistory(notas).length === 0 ? (
                        <div className="flex-1 flex flex-col items-center justify-center p-4 text-center text-white/40">
                          <StickyNote className="w-10 h-10 mb-2 opacity-25 text-orange-400" />
                          <p className="text-xs font-semibold text-white/60">
                            No hay notas registradas
                          </p>
                          <p className="text-[11px] text-white/40 mt-1 max-w-xs">
                            Escribe una nueva nota en el panel contiguo. Al
                            guardar, se registrará con la fecha del día actual.
                          </p>
                        </div>
                      ) : (
                        <div className="flex-1 overflow-y-auto space-y-2.5 pr-1 min-h-0">
                          {parseNotesHistory(notas).map((item) => (
                            <div
                              key={item.id}
                              className="bg-zinc-900/90 border border-white/10 rounded-xl p-3 hover:border-white/20 transition-colors shadow-sm">
                              <div className="flex items-center gap-2 mb-1.5">
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-mono font-bold bg-orange-500/15 text-orange-400 border border-orange-500/30">
                                  <Calendar className="w-3 h-3" />
                                  {item.timestamp || "Fecha no registrada"}
                                </span>
                              </div>
                              <p className="text-xs md:text-sm text-zinc-200 whitespace-pre-wrap leading-relaxed">
                                {item.contenido}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Editor de Nueva Nota */}
                    <div className="w-full md:w-80 lg:w-96 flex flex-col shrink-0 bg-zinc-900/70 border border-white/10 rounded-xl p-3.5">
                      <div className="flex items-center justify-between mb-2 shrink-0">
                        <span className="text-[11px] font-bold text-white/70 uppercase tracking-wider flex items-center gap-1.5">
                          <Plus className="w-3.5 h-3.5 text-orange-400" />
                          Nueva Nota
                        </span>
                        <span className="text-[10px] font-mono text-orange-400 bg-orange-500/10 px-2 py-0.5 rounded border border-orange-500/20">
                          {formatTimestamp()}
                        </span>
                      </div>
                      <p className="text-[11px] text-white/50 mb-2 leading-tight">
                        Escribe las observaciones de hoy. Se anexará
                        automáticamente con la fecha al guardar.
                      </p>
                      <textarea
                        value={nuevaNota}
                        onChange={(e) => setNuevaNota(e.target.value)}
                        placeholder="Escribe aquí las observaciones, condiciones o novedades de hoy..."
                        rows={5}
                        className="flex-1 w-full bg-zinc-950 border border-white/10 rounded-xl px-3 py-2.5 text-xs md:text-sm text-white placeholder:text-white/25 focus:outline-none focus:border-orange-500/50 resize-none leading-relaxed"
                      />
                      <div className="mt-2.5 pt-2 border-t border-white/5 flex items-center justify-between text-[11px] text-white/40">
                        <span>Se guardará al pulsar:</span>
                        <span className="font-semibold text-orange-400">
                          "Guardar Cambios"
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          {firmaFotoUrl && (
            <div className="bg-zinc-900 px-4 py-2 border-t border-white/10 flex items-center justify-center gap-4 shrink-0">
              <span className="text-xs text-white/50 uppercase font-bold tracking-wider">
                Foto del cliente
              </span>
              <img
                src={firmaFotoUrl}
                alt="Foto del cliente"
                className="h-12 w-12 object-cover bg-white/5 rounded p-0.5 cursor-pointer hover:opacity-80 transition-opacity"
                onClick={() => setShowFotoModal(true)}
              />
              <button
                type="button"
                onClick={() => setShowFotoModal(true)}
                className="ml-2 text-xs font-semibold text-blue-400 hover:text-blue-300 underline">
                Ver foto
              </button>
            </div>
          )}

          {firmaFotoUrl && showFotoModal && (
            <div
              className="fixed inset-0 bg-black/90 flex items-center justify-center z-[100]"
              role="dialog"
              aria-modal="true"
              aria-label="Foto del cliente"
              onClick={() => setShowFotoModal(false)}>
              <div
                className="relative w-full max-w-4xl max-h-screen p-4 flex flex-col items-center justify-center"
                onClick={(e) => e.stopPropagation()}>
                <div className="absolute top-4 right-4 flex gap-2">
                  <a
                    href={firmaFotoUrl}
                    download={fotoClienteDownloadName}
                    className="bg-zinc-800/80 hover:bg-zinc-700 p-2 rounded-full text-white backdrop-blur-sm transition-colors"
                    title="Descargar foto">
                    <Download className="w-5 h-5" />
                  </a>
                  <button
                    type="button"
                    onClick={() => setShowFotoModal(false)}
                    className="bg-zinc-800/80 hover:bg-zinc-700 p-2 rounded-full text-white backdrop-blur-sm transition-colors"
                    aria-label="Cerrar foto">
                    <X className="w-5 h-5" />
                  </button>
                </div>
                <img
                  src={firmaFotoUrl}
                  alt="Foto del cliente (Pantalla completa)"
                  className="max-h-[85vh] max-w-full object-contain rounded-lg shadow-2xl"
                />
              </div>
            </div>
          )}

          {/* Footer */}
          <div className="flex shrink-0 flex-col gap-2 border-t border-white/10 bg-zinc-800 px-4 py-3 sm:flex-row">
            <button
              onClick={onClose}
              className="flex-1 px-4 py-2.5 rounded-xl text-sm font-bold text-white/70 hover:text-white bg-white/5 hover:bg-white/10 transition-colors">
              Cancelar
            </button>
            <button
              onClick={handleDownloadPdf}
              disabled={saving || loading || !puedeDescargarPdf}
              title={
                puedeDescargarPdf
                  ? "Descargar PDF"
                  : "Requiere al menos un producto"
              }
              className="flex-1 bg-blue-600 hover:bg-blue-500 active:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed text-white px-4 py-2.5 rounded-xl text-sm font-bold flex items-center justify-center gap-2 transition-colors">
              <Download className="w-4 h-4" />
              PDF
            </button>
            {!bloqueada && (
              <>
                <button
                  onClick={handleSaveWithoutFirma}
                  disabled={saving || loading}
                  className="flex-1 bg-zinc-700 hover:bg-zinc-600 active:bg-zinc-700 disabled:opacity-50 text-white px-4 py-2.5 rounded-xl text-sm font-bold flex items-center justify-center gap-2 transition-colors">
                  <Save className="w-4 h-4" />
                  Guardar Cambios
                </button>
                <button
                  onClick={handleSave}
                  disabled={saving || loading}
                  className="flex-1 bg-orange-500 hover:bg-orange-400 active:bg-orange-600 disabled:opacity-50 text-white px-4 py-2.5 rounded-xl text-sm font-bold flex items-center justify-center gap-2 transition-colors shadow-lg shadow-orange-500/20">
                  {saving ? (
                    <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-white"></div>
                  ) : (
                    <Save className="w-4 h-4" />
                  )}
                  {firmaUrl ? "Guardar Cambios" : "Firma Cliente"}
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </>
  );
}
