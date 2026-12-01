"""Nucleo de tareas: validacion, permisos por accion y estados (puro, sin BD ni Flask)."""
from datetime import datetime

ESTADOS = ("pendiente", "en_curso", "hecha", "cancelada")
PRIORIDADES = ("baja", "normal", "alta")
CATEGORIAS = ("general", "internet", "camaras")
ROLES_ASIGNABLES = {"tecnico", "usuario", "moderador", "administrador", "superadmin"}

_ENUMS = {"categoria": CATEGORIAS, "prioridad": PRIORIDADES, "estado": ESTADOS}


def _entero(valor):
    if isinstance(valor, bool):
        raise ValueError
    if isinstance(valor, int):
        return valor
    return int(str(valor).strip())


def _texto(valor):
    return "" if valor is None else str(valor).strip()


def _campo(campo, valor):
    """Devuelve el valor normalizado o lanza ValueError con el mensaje de error."""
    if campo == "titulo":
        t = _texto(valor)
        if not 1 <= len(t) <= 200:
            raise ValueError("El título es obligatorio y debe tener entre 1 y 200 caracteres")
        return t
    if campo == "notas":
        return _texto(valor)
    if campo == "idcliente":
        if valor is None or _texto(valor) == "":
            return None
        try:
            return _entero(valor)
        except (ValueError, TypeError):
            raise ValueError("Cliente inválido")
    if campo == "telefono":
        t = _texto(valor)
        if t and not (t.isascii() and t.isdigit()):
            raise ValueError("El teléfono solo puede contener dígitos")
        if len(t) > 50:
            raise ValueError("El teléfono admite como máximo 50 dígitos")
        return t
    if campo == "direccion":
        t = _texto(valor)
        if len(t) > 255:
            raise ValueError("La dirección admite como máximo 255 caracteres")
        return t
    if campo in _ENUMS:
        t = _texto(valor).lower()
        if t not in _ENUMS[campo]:
            raise ValueError(f"{campo.capitalize()} inválida: use {', '.join(_ENUMS[campo])}")
        return t
    if campo == "asignado":
        try:
            return _entero(valor)
        except (ValueError, TypeError):
            raise ValueError("Asignado inválido")
    if campo == "fecha_limite":
        t = _texto(valor)
        if not t:
            return None
        try:
            d = datetime.strptime(t, "%Y-%m-%d")
        except ValueError:
            raise ValueError("La fecha límite debe tener formato AAAA-MM-DD y existir")
        if d.year < 2000:
            raise ValueError("La fecha límite debe ser del año 2000 en adelante")
        return t
    if campo == "hora":
        t = _texto(valor)
        if not t:
            return None
        try:
            datetime.strptime(t, "%H:%M")
        except ValueError:
            raise ValueError("La hora debe tener formato HH:MM")
        return t
    return valor


_CAMPOS = ("titulo", "notas", "idcliente", "telefono", "direccion", "categoria",
           "prioridad", "estado", "asignado", "fecha_limite", "hora")


def validar_tarea(data, parcial):
    data = data or {}
    limpio, errores = {}, []
    if not parcial:
        for req in ("titulo", "asignado"):
            if req not in data or data[req] is None or _texto(data[req]) == "":
                errores.append("El título es obligatorio" if req == "titulo"
                               else "Debe indicar a quién se asigna la tarea")
    for campo in _CAMPOS:
        if campo not in data:
            continue
        if campo in ("titulo", "asignado") and not parcial and (
                data[campo] is None or _texto(data[campo]) == ""):
            continue  # ya reportado como requerido
        try:
            limpio[campo] = _campo(campo, data[campo])
        except ValueError as e:
            errores.append(str(e))
    return limpio, errores


def asignable(destino, solo_lectura):
    if not destino or solo_lectura:
        return False
    if not destino.get("habilitado"):
        return False
    return str(destino.get("rol") or "").strip().lower() in ROLES_ASIGNABLES


def puede_crear(yo_id, asignado, permisos):
    if not permisos.get("tareas.crear"):
        return "No tiene permiso para crear tareas"
    if asignado != yo_id and not permisos.get("tareas.asignar"):
        return "No tiene permiso para asignar tareas a otras personas"
    return None


def puede_editar(yo_id, tarea, cambios, permisos):
    propia = yo_id in (tarea.get("asignado"), tarea.get("creador"))
    if not propia and not permisos.get("tareas.editar_todas"):
        return "No tiene permiso para editar tareas de otras personas"
    if "asignado" in cambios and cambios["asignado"] != tarea.get("asignado") \
            and not permisos.get("tareas.asignar"):
        return "No tiene permiso para reasignar tareas a otras personas"
    return None


def aplicar_estado(cambios, yo_id, ahora, estado_actual=None):
    res = dict(cambios)
    if "estado" not in res:
        return res
    if res["estado"] == "hecha":
        if estado_actual == "hecha":
            return res  # ya estaba hecha: conserva completada_en/completada_por originales
        res["completada_en"] = ahora
        res["completada_por"] = yo_id
    else:
        res["completada_en"] = None
        res["completada_por"] = None
    return res


MSG_CONTACTO_CLIENTE = "El teléfono y la dirección se toman del cliente"


def normalizar_contacto(cambios, actual):
    """3FN: con idcliente final, telefono/direccion quedan NULL. Devuelve (cambios, error)."""
    res = dict(cambios)
    if res.get("idcliente", (actual or {}).get("idcliente")) is None:
        return res, None
    if res.get("telefono") or res.get("direccion"):
        return res, MSG_CONTACTO_CLIENTE
    res["telefono"] = None
    res["direccion"] = None
    return res, None
