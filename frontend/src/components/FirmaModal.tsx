import { useRef, useState, useEffect } from "react";
import { Camera, Check, PenLine, RotateCcw, X, ScrollText, ShieldCheck, MessageSquare, AlertCircle } from "lucide-react";

export interface OptinData {
  nombre: string;
  telefono: string;
  service: boolean;
  promo: boolean;
}

export interface ClienteFirmaInfo {
  nombre?: string;
  telefono?: string;
}

interface FirmaModalProps {
  onConfirm: (firmaBlob: Blob, fotoFile?: File, optin?: OptinData) => void;
  onCancel: () => void;
  showLeyenda?: boolean;
  requirePhoto?: boolean;
  cliente?: ClienteFirmaInfo | null;
}

export default function FirmaModal({
  onConfirm,
  onCancel,
  showLeyenda: _showLeyenda = false,
  requirePhoto = false,
  cliente,
}: FirmaModalProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isDrawing, setIsDrawing] = useState(false);
  const [hasFirma, setHasFirma] = useState(false);
  const [fotoFile, setFotoFile] = useState<File | null>(null);
  const [fotoPreview, setFotoPreview] = useState<string | null>(null);
  const [showPhoto, setShowPhoto] = useState(false);
  const [aceptaTerminos, setAceptaTerminos] = useState(false);
  const [showTerminosModal, setShowTerminosModal] = useState(false);

  // Opt-in 10DLC / SMS fields
  const [nombre, setNombre] = useState(cliente?.nombre || "");
  const [telefono, setTelefono] = useState(cliente?.telefono || "");
  const [optinService, setOptinService] = useState(true);
  const [optinPromo, setOptinPromo] = useState(false);

  useEffect(() => {
    if (cliente?.nombre && !nombre) setNombre(cliente.nombre);
    if (cliente?.telefono && !telefono) setTelefono(cliente.telefono);
  }, [cliente]);

  // Auto‑open file picker (front camera) when the user wants to add a photo
  useEffect(() => {
    if (showPhoto && fileInputRef.current) {
      fileInputRef.current.click();
    }
  }, [showPhoto]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }, []);

  useEffect(() => {
    return () => {
      if (fotoPreview) URL.revokeObjectURL(fotoPreview);
    };
  }, [fotoPreview]);

  const getPos = (e: React.MouseEvent | React.TouchEvent) => {
    const canvas = canvasRef.current!;
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / rect.width;
    const scaleY = canvas.height / rect.height;
    if ("touches" in e) {
      return {
        x: (e.touches[0].clientX - rect.left) * scaleX,
        y: (e.touches[0].clientY - rect.top) * scaleY,
      };
    }
    return {
      x: ((e as React.MouseEvent).clientX - rect.left) * scaleX,
      y: ((e as React.MouseEvent).clientY - rect.top) * scaleY,
    };
  };

  const startDrawing = (e: React.MouseEvent | React.TouchEvent) => {
    e.preventDefault();
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const { x, y } = getPos(e);
    ctx.beginPath();
    ctx.moveTo(x, y);
    setIsDrawing(true);
    setHasFirma(true);
  };

  const draw = (e: React.MouseEvent | React.TouchEvent) => {
    e.preventDefault();
    if (!isDrawing) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const { x, y } = getPos(e);
    ctx.lineWidth = 2.5;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#1a1a2e";
    ctx.lineTo(x, y);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(x, y);
  };

  const stopDrawing = (e: React.MouseEvent | React.TouchEvent) => {
    e.preventDefault();
    setIsDrawing(false);
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    ctx?.beginPath();
  };

  const clearFirma = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    setHasFirma(false);
  };

  const handleFotoChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] || null;
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      alert("La foto debe ser una imagen.");
      e.target.value = "";
      return;
    }
    if (fotoPreview) URL.revokeObjectURL(fotoPreview);
    setFotoFile(file);
    setFotoPreview(URL.createObjectURL(file));
  };

  const clearFoto = () => {
    if (fotoPreview) URL.revokeObjectURL(fotoPreview);
    setFotoFile(null);
    setFotoPreview(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const phoneDigits = telefono.replace(/\D/g, "").replace(/^1(\d{10})$/, "$1");
  const isPhoneValid = phoneDigits.length === 10;
  const isNombreValid = nombre.trim().length >= 3;

  const handleConfirm = () => {
    if (!optinService) {
      alert("Debe aceptar la recepción de avisos de servicio y facturación (obligatorio mientras mantenga contratados nuestros servicios).");
      return;
    }
    if (!isNombreValid) {
      alert("Por favor ingrese el nombre completo del cliente (mínimo 3 caracteres).");
      return;
    }
    if (!isPhoneValid) {
      alert("Por favor ingrese un número de celular válido de 10 dígitos para el registro de mensajes.");
      return;
    }
    if (!aceptaTerminos) {
      alert("Debe confirmar que el cliente acepta los términos y condiciones antes de continuar.");
      setShowTerminosModal(true);
      return;
    }
    if (requirePhoto && !fotoFile) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    canvas.toBlob(
      (blob) => {
        if (blob) {
          onConfirm(blob, fotoFile || undefined, {
            nombre: nombre.trim(),
            telefono: phoneDigits,
            service: optinService,
            promo: optinPromo,
          });
        }
      },
      "image/png",
      0.95,
    );
  };

  return (
    <>
      {showTerminosModal && (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/85 p-3 backdrop-blur-sm sm:p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => setShowTerminosModal(false)}
        >
          <div
            className="flex max-h-[calc(100dvh-1.5rem)] w-full max-w-2xl flex-col overflow-hidden rounded-xl bg-white text-slate-800 shadow-[var(--shadow-lg)] sm:max-h-[90dvh]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="bg-slate-800 px-5 py-4 border-b border-slate-700 flex justify-between items-center shrink-0">
              <div className="flex items-center gap-2.5">
                <div className="bg-orange-500/20 p-2 rounded-lg border border-orange-500/30 text-orange-400">
                  <ScrollText className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-white">
                    Términos y Condiciones
                  </h3>
                  <p className="text-xs text-[var(--text-3)]">
                    TS Network · Políticas, Garantía y Autorizaciones
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowTerminosModal(false)}
                className="p-1.5 hover:bg-[var(--surface-raised)] rounded-xl transition-colors text-[var(--text-3)] hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-4 text-xs leading-relaxed text-slate-700">
              <div className="bg-red-50 border border-red-200 rounded-xl p-3.5 text-red-900">
                <h4 className="font-bold text-red-800 uppercase tracking-wide mb-1 text-xs">
                  Aviso Importante y Garantía
                </h4>
                <p className="font-bold text-red-700">
                  EN CASO DE INCUMPLIMIENTO DEL PLAN DE PAGOS, LA EMPRESA SE RESERVA EL DERECHO DE RETIRAR LOS EQUIPOS INSTALADOS.
                </p>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5">
                <h4 className="font-bold text-orange-700 text-xs uppercase tracking-wide">
                  Términos y Condiciones del Servicio:
                </h4>
                <p>
                  Al utilizar nuestros servicios usted acepta los términos y condiciones de TS Network.
                </p>
                <p>
                  El equipo de cámaras pasa a ser del cliente una vez que termina de pagar el trabajo en su totalidad.
                </p>
                <p>
                  El cliente no puede alterar o cambiar los accesos al equipo ni resetear hasta que no quede saldado el total de la deuda.
                </p>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5">
                <h4 className="font-bold text-orange-700 text-xs uppercase tracking-wide">
                  Términos de Garantía:
                </h4>
                <p>
                  La garantía <strong>NO CUBRE</strong> equipos con golpes o daños físicos, cables dañados por causas externas ni fallas provocadas por variaciones, descargas o subidas de tensión eléctrica.
                </p>
                <p>
                  Los equipos cuentan con una <strong>garantía de 6 meses</strong>, aplicable únicamente a fallas atribuibles al propio equipo.
                </p>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5">
                <h4 className="font-bold text-orange-700 text-xs uppercase tracking-wide">
                  Términos de Pago y Propiedad:
                </h4>
                <p>
                  El equipo de cámaras pasa a ser del cliente una vez que termina de pagar el trabajo en su totalidad.
                </p>
                <p>
                  Cuando exista un plan de pagos, se generará un usuario y contraseña provisional. El cliente no puede alterar o cambiar los accesos al equipo ni resetear hasta que no quede saldado el total de la deuda. Una vez finalizado el plan de pagos y saldado el total, el acceso se establecerá como principal.
                </p>
                <p>
                  Si el cliente no completa el plan de pagos dentro del plazo establecido, la empresa podrá proceder con la desinstalación y recuperación del equipo suministrado. Como consecuencia del incumplimiento, se aplicará un cargo de <strong>US$1,000</strong> por concepto de desinstalación, recuperación del equipo y gastos administrativos.
                </p>
                <p>
                  Ante la negativa del cliente a devolver el equipo o cualquier impedimento para su recuperación, la empresa se reserva el derecho de iniciar las acciones legales correspondientes para recuperar el equipo.
                </p>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5">
                <h4 className="font-bold text-orange-700 text-xs uppercase tracking-wide">
                  Autorización para el Manejo de Información Personal e Identificación
                </h4>
                <p>
                  El cliente autoriza expresamente a TS Network a recopilar, almacenar y procesar la información personal proporcionada durante la contratación, instalación, mantenimiento, soporte y administración de los servicios contratados.
                </p>
                <p>
                  Como parte del proceso de verificación de identidad y documentación de la instalación, el cliente autoriza a TS Network a tomar y conservar una fotografía o copia de una identificación oficial vigente, incluyendo licencia de conducir, identificación estatal, pasaporte u otro documento válido presentado voluntariamente por el cliente.
                </p>
                <p>
                  La información y la copia de la identificación podrán ser almacenadas en los sistemas internos y CRM de TS Network y utilizadas exclusivamente para fines relacionados con:
                </p>
                <ul className="list-disc list-inside space-y-0.5 text-slate-600 pl-1">
                  <li>Verificación de identidad del cliente.</li>
                  <li>Documentación y validación de la instalación o servicio realizado.</li>
                  <li>Administración de contratos, órdenes de trabajo y cuentas de clientes.</li>
                  <li>Facturación, pagos y cobranza.</li>
                  <li>Prevención de fraude y resolución de disputas.</li>
                  <li>Cumplimiento de obligaciones legales o regulatorias aplicables.</li>
                </ul>
                <p className="pt-1 text-slate-600">
                  TS Network se compromete a utilizar medidas razonables de seguridad para proteger esta información y limitar su acceso al personal autorizado.
                </p>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5">
                <h4 className="font-bold text-orange-700 text-xs uppercase tracking-wide">
                  Autorización de Contacto
                </h4>
                <p>
                  El cliente autoriza a TS Network a comunicarse con él utilizando el número telefónico, correo electrónico u otros medios de contacto proporcionados, incluyendo llamadas telefónicas, mensajes SMS, WhatsApp y correo electrónico, para asuntos relacionados con:
                </p>
                <ul className="list-disc list-inside space-y-0.5 text-slate-600 pl-1">
                  <li>Instalaciones y citas.</li>
                  <li>Servicio técnico y soporte.</li>
                  <li>Facturación y recordatorios de pago.</li>
                  <li>Cobranza de saldos pendientes.</li>
                  <li>Renovaciones, mantenimiento y actualizaciones relacionadas con los servicios contratados.</li>
                </ul>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5">
                <h4 className="font-bold text-orange-700 text-xs uppercase tracking-wide">
                  Consentimiento para Comunicaciones Promocionales
                </h4>
                <p>
                  Asimismo, el cliente autoriza a TS Network a enviarle ocasionalmente información sobre promociones, ofertas, nuevos productos y servicios mediante llamadas telefónicas, mensajes de texto, WhatsApp o correo electrónico.
                </p>
                <p>
                  El consentimiento para recibir comunicaciones promocionales no es una condición para comprar productos o contratar servicios con TS Network.
                </p>
                <p>
                  El cliente podrá solicitar en cualquier momento dejar de recibir comunicaciones promocionales respondiendo STOP, solicitándolo directamente a TS Network o utilizando cualquier otro mecanismo de cancelación proporcionado por la empresa. La cancelación de comunicaciones promocionales no impedirá que TS Network continúe enviando comunicaciones necesarias relacionadas con servicios contratados, facturación, cobranza, seguridad de la cuenta o asuntos administrativos.
                </p>
              </div>

              <div className="bg-slate-50 border border-slate-200 rounded-xl p-3.5 space-y-1.5">
                <h4 className="font-bold text-orange-700 text-xs uppercase tracking-wide">
                  Modificación de Términos y Condiciones:
                </h4>
                <p>
                  Los términos y condiciones pueden cambiar y es obligación del cliente revisar periódicamente la página para informarse sobre estos cambios.
                </p>
              </div>

              <div className="bg-orange-50 border border-orange-200 rounded-xl p-3.5 text-orange-900">
                <h4 className="font-bold text-orange-800 uppercase tracking-wide mb-1 text-xs">
                  Aceptación del Cliente
                </h4>
                <p>
                  Al utilizar nuestros servicios y firmar este documento, usted acepta los términos y condiciones de TS Network. El cliente declara que ha leído, comprendido y acepta los términos anteriormente establecidos, incluyendo que el equipo de cámaras pasa a ser de su propiedad una vez terminado de pagar el trabajo en su totalidad, que no puede alterar o cambiar los accesos al equipo ni resetear hasta que no quede saldado el total de la deuda, el manejo de su información personal, la conservación de su identificación para fines comerciales legítimos, las autorizaciones de contacto seleccionadas, y que los términos y condiciones pueden cambiar y es su obligación revisar periódicamente la página para informarse sobre estos cambios.
                </p>
              </div>
            </div>

            <div className="flex shrink-0 flex-col-reverse gap-2 border-t border-slate-200 bg-slate-100 px-4 py-3 sm:flex-row sm:justify-end sm:px-5">
              <button
                type="button"
                onClick={() => setShowTerminosModal(false)}
                className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-700 hover:bg-slate-200 transition-colors"
              >
                Cerrar
              </button>
              <button
                type="button"
                onClick={() => {
                  setAceptaTerminos(true);
                  setShowTerminosModal(false);
                }}
                className="px-4 py-2 rounded-xl text-xs font-bold bg-orange-600 hover:bg-orange-500 text-white transition-colors flex items-center gap-1.5 shadow-md shadow-orange-500/20"
              >
                <ShieldCheck className="w-4 h-4" />
                Aceptar Términos y Condiciones
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-2 backdrop-blur-sm sm:p-4">
        <div
          className="flex max-h-[calc(100dvh-1rem)] w-full max-w-md flex-col overflow-hidden rounded-xl bg-white/95 shadow-[var(--shadow-lg)] backdrop-blur-md sm:max-h-[95dvh] sm:max-w-2xl"
          style={{ animation: "fadeScaleIn 0.25s ease-out" }}>
          <div className="min-h-0 flex-1 overflow-y-auto p-3 overscroll-contain sm:p-4">
            <div className="bg-gradient-to-r from-slate-800 to-slate-700 px-5 py-4 flex items-center justify-between rounded-xl mb-3">
              <div className="flex items-center gap-3">
                <div className="rounded-xl border border-white/15 bg-white/10 p-2">
                  <PenLine className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h2 className="text-white font-bold text-base leading-tight">
                    Firma del Cliente
                  </h2>
                  <p className="mt-0.5 text-xs text-white/70">
                    Firme para confirmar los trabajos y autorizaciones del servicio
                  </p>
                </div>
              </div>
              <button
                onClick={onCancel}
                className="rounded-xl p-1.5 text-white/70 transition-colors hover:bg-white/10 hover:text-white">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-1 sm:p-2 flex flex-col gap-3">
              {requirePhoto && (
                <div className="border border-yellow-300 bg-yellow-50 rounded-xl p-3 text-yellow-900 text-xs leading-relaxed">
                  <strong>Importante:</strong> Al firmar, también se capturará una
                  foto del cliente con la cámara frontal o selector del
                  dispositivo para registrar la identidad en esta hoja de
                  instalación.
                </div>
              )}

              {/* Formulario de Autorización de Mensajes SMS (Opt-In 10DLC) */}
              <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-3.5 space-y-3 text-slate-800">
                <div className="flex items-center gap-2 border-b border-blue-200/80 pb-2">
                  <div className="p-1.5 bg-blue-600 text-white rounded-lg">
                    <MessageSquare className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-xs font-bold text-blue-950 uppercase tracking-wide">
                      Reciba avisos por mensaje de texto (SMS Opt-in)
                    </h3>
                    <p className="text-[11px] text-blue-700 leading-tight">
                      Autorice a TS Network a enviarle mensajes sobre su servicio y facturación (10DLC / TCPA)
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                      Nombre completo / Full name <span className="text-red-500">*</span>
                    </label>
                    <input
                      type="text"
                      value={nombre}
                      onChange={(e) => setNombre(e.target.value)}
                      placeholder="Nombre del cliente"
                      maxLength={120}
                      className="w-full text-xs px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                    {!isNombreValid && nombre.length > 0 && (
                      <p className="text-[10px] text-red-600 mt-0.5">Mínimo 3 caracteres</p>
                    )}
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold text-slate-700 mb-1">
                      Número de celular / Mobile number <span className="text-red-500">*</span>
                    </label>
                    <input
                      type="tel"
                      value={telefono}
                      onChange={(e) => setTelefono(e.target.value)}
                      placeholder="956-555-0123"
                      maxLength={20}
                      className="w-full text-xs px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                    />
                    {!isPhoneValid && telefono.length > 0 && (
                      <p className="text-[10px] text-red-600 mt-0.5">
                        Debe ser un celular de 10 dígitos (actual: {phoneDigits.length})
                      </p>
                    )}
                  </div>
                </div>

                {/* Casilla 1: Obligatoria mientras tengan servicios */}
                <label
                  className={`flex items-start gap-2.5 p-2.5 rounded-lg border cursor-pointer select-none transition-colors ${
                    optinService ? "bg-white border-blue-300 shadow-sm" : "bg-red-50 border-red-300"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={optinService}
                    onChange={(e) => setOptinService(e.target.checked)}
                    className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500/20 cursor-pointer accent-blue-600 shrink-0"
                  />
                  <div className="text-[11px] leading-relaxed text-slate-700 space-y-1">
                    <div>
                      <strong className="text-slate-900">Avisos de mi servicio y facturación.</strong>{" "}
                      <span className="inline-block bg-blue-100 text-blue-800 font-bold px-1.5 py-0.5 rounded text-[10px]">
                        Obligatorio
                      </span>
                    </div>
                    <p className="text-slate-600">
                      Acepto recibir mensajes de texto de TS Network (REHDER INVESTMENT LLC) en este número sobre mi servicio, citas de instalación, soporte técnico, fallas de servicio y recordatorios de facturación y pago por falta de pago. La frecuencia varía. Pueden aplicar tarifas de mensajes y datos. Responda STOP para cancelar o HELP para ayuda. Obligatorio mientras mantenga activos nuestros servicios.
                    </p>
                    <p className="text-[10px] text-slate-500 italic">
                      I agree to receive text messages from TS Network (REHDER INVESTMENT LLC) at the mobile number provided about my service, installation and appointment confirmations, technical support, service outages, and billing and payment reminders. Message frequency varies. Msg &amp; data rates may apply. Reply STOP to opt out at any time, or HELP for help. Mandatory while having our services.
                    </p>
                  </div>
                </label>

                {!optinService && (
                  <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-300 text-amber-900 text-[11px] flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 text-amber-600" />
                    <span>Esta autorización es obligatoria para recibir facturas, citas y notificaciones mientras mantenga contratados nuestros servicios.</span>
                  </div>
                )}

                {/* Casilla 2: Opcional (Propaganda / Publicidad) */}
                <label className="flex items-start gap-2.5 p-2.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 cursor-pointer select-none transition-colors">
                  <input
                    type="checkbox"
                    checked={optinPromo}
                    onChange={(e) => setOptinPromo(e.target.checked)}
                    className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500/20 cursor-pointer accent-blue-600 shrink-0"
                  />
                  <div className="text-[11px] leading-relaxed text-slate-700 space-y-1">
                    <div>
                      <strong className="text-slate-900">Promociones y publicidad.</strong>{" "}
                      <span className="inline-block bg-slate-100 text-slate-600 font-semibold px-1.5 py-0.5 rounded text-[10px]">
                        Opcional
                      </span>
                    </div>
                    <p className="text-slate-600">
                      También acepto recibir promociones ocasionales y publicidad por mensaje de texto sobre planes de internet y cámaras de seguridad. Responda STOP para cancelar. No es condición de compra.
                    </p>
                    <p className="text-[10px] text-slate-500 italic">
                      I also agree to receive occasional promotional text messages from TS Network about internet and security camera plans. Message frequency varies. Msg &amp; data rates may apply. Reply STOP to opt out. Consent is not a condition of purchase.
                    </p>
                  </div>
                </label>

                <p className="text-[10px] text-slate-500 leading-tight">
                  Al firmar y presionar «Confirmar y Guardar», su nombre y firma electrónica registran la fecha y hora de su autorización. No vendemos ni compartimos su número con terceros para marketing.
                </p>
              </div>

              {/* Confirmación de Términos y Condiciones */}
              <div className="flex flex-col items-start justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3 sm:flex-row sm:items-center">
                <label className="flex items-center gap-2.5 cursor-pointer select-none text-xs text-slate-700">
                  <input
                    type="checkbox"
                    checked={aceptaTerminos}
                    onChange={(e) => setAceptaTerminos(e.target.checked)}
                    className="h-4 w-4 rounded border-slate-300 bg-white text-orange-600 focus:ring-orange-500/20 cursor-pointer accent-orange-500 shrink-0"
                  />
                  <span className="leading-tight">
                    Confirmo que el cliente acepta los{" "}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        setShowTerminosModal(true);
                      }}
                      className="text-orange-600 hover:text-orange-700 underline font-bold cursor-pointer inline"
                    >
                      términos y condiciones
                    </button>
                  </span>
                </label>
                {aceptaTerminos && (
                  <span className="text-[11px] font-semibold text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200 flex items-center gap-1 shrink-0">
                    <Check className="w-3 h-3" /> Aceptados
                  </span>
                )}
              </div>

              {!showPhoto && !requirePhoto && (
                <button
                  type="button"
                  onClick={() => setShowPhoto(true)}
                  className="w-full flex items-center justify-center gap-2 px-4 py-3 rounded-xl text-sm font-bold text-slate-700 bg-white border border-dashed border-slate-300 hover:bg-slate-100 transition-colors">
                  <Camera className="w-4 h-4" />
                  Agregar foto (opcional)
                </button>
              )}

              {showPhoto && (
                <div className="border border-slate-200 rounded-xl p-3 bg-slate-50">
                  <p className="text-xs font-bold text-slate-600 uppercase tracking-wider mb-2">
                    Foto del cliente
                  </p>
                  {fotoPreview ? (
                    <div className="flex items-center gap-3">
                      <img
                        src={fotoPreview}
                        alt="Foto del cliente"
                        className="h-16 w-16 sm:h-24 sm:w-24 rounded-lg object-cover border border-slate-200 bg-white"
                      />
                      <div className="flex-1 min-w-0">
                        <p className="text-xs text-slate-600 truncate mb-2">
                          {fotoFile?.name}
                        </p>
                        <button
                          type="button"
                          onClick={clearFoto}
                          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-bold text-slate-700 bg-white border border-slate-200 hover:bg-slate-100 transition-colors">
                          <RotateCcw className="w-3.5 h-3.5" />
                          Volver a tomar
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="w-full flex items-center justify-center gap-2 px-4 py-3 rounded-xl text-sm font-bold text-slate-700 bg-white border border-dashed border-slate-300 hover:bg-slate-100 transition-colors">
                      <Camera className="w-4 h-4" />
                      Tomar foto
                    </button>
                  )}
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="image/*"
                    capture="user"
                    onChange={handleFotoChange}
                    className="hidden"
                  />
                </div>
              )}

              <p className="text-slate-500 text-xs text-center font-medium">
                Firme con el dedo o el mouse en el area de abajo
              </p>
              <div className="relative">
                {/* Overlay for drawing instructions */}
                <div
                  className={`absolute inset-x-0 top-4 flex justify-center ${hasFirma ? "hidden" : ""}`}>
                  <div className="rounded-md bg-white/90 px-2 py-1 shadow-sm backdrop-blur-sm flex items-center gap-2">
                    <PenLine className="w-5 h-5 text-gray-800" />
                    <span className="text-sm font-semibold text-gray-800">
                      Firme aquí
                    </span>
                  </div>
                </div>
                <div
                  className="relative overflow-hidden"
                  style={{ touchAction: "none" }}>
                  <canvas
                    ref={canvasRef}
                    width={600}
                    height={220}
                    className="w-full h-44 cursor-crosshair block bg-slate-50 border rounded-lg"
                    onMouseDown={startDrawing}
                    onMouseMove={draw}
                    onMouseUp={stopDrawing}
                    onMouseLeave={stopDrawing}
                    onTouchStart={startDrawing}
                    onTouchMove={draw}
                    onTouchEnd={stopDrawing}
                    onTouchCancel={stopDrawing}
                  />
                </div>
              </div>
            </div>

            <div className="mt-1 grid grid-cols-2 gap-2 border-t border-slate-200 bg-slate-50 p-3 sm:grid-cols-[auto_minmax(0,1fr)_minmax(0,1fr)] sm:p-4">
              <button
                onClick={clearFirma}
                disabled={!hasFirma}
                className="flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold text-slate-600 bg-slate-100 hover:bg-slate-200 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
                <RotateCcw className="w-4 h-4" />
                Limpiar
              </button>
              <button
                onClick={onCancel}
                className="w-full rounded-xl bg-slate-100 px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-200">
                Cancelar
              </button>
              <button
                onClick={handleConfirm}
                disabled={
                  !hasFirma ||
                  !aceptaTerminos ||
                  !optinService ||
                  !isNombreValid ||
                  !isPhoneValid ||
                  (requirePhoto && !fotoFile)
                }
                className="col-span-2 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-emerald-500 to-emerald-600 px-4 py-2.5 text-sm font-bold text-white shadow-lg shadow-emerald-500/30 transition-all hover:from-emerald-400 hover:to-emerald-500 disabled:cursor-not-allowed disabled:opacity-50 sm:col-span-1">
                <Check className="w-4 h-4" />
                Confirmar y Guardar
              </button>
            </div>
          </div>

          <style>{`\n          @keyframes fadeScaleIn {\n            from { opacity: 0; transform: scale(0.92); }\n            to   { opacity: 1; transform: scale(1); }\n          }\n        `}</style>
        </div>
      </div>
    </>
  );
}
