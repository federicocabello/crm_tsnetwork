"""Permisos por usuario: catalogo, valores por defecto y reglas (sin acceso a BD)."""

CATALOGO = [
    {
        "modulo": "tareas",
        "titulo": "Tareas",
        "permisos": [
            {"clave": "tareas.acceso", "titulo": "Acceso al menú Tareas",
             "descripcion": "Ver el menú Tareas y las tareas de todos"},
            {"clave": "tareas.crear", "titulo": "Crear tareas",
             "descripcion": "Crear tareas para sí mismo"},
            {"clave": "tareas.asignar", "titulo": "Asignar a otros",
             "descripcion": "Crear o reasignar tareas a otras personas"},
            {"clave": "tareas.editar_todas", "titulo": "Editar o cancelar tareas de otros",
             "descripcion": "Editar o cancelar tareas que son de otras personas"},
            {"clave": "tareas.plantillas", "titulo": "Recurrentes",
             "descripcion": "Crear, editar y desactivar recurrentes (se aplicará en la próxima entrega)"},
        ],
    }
]

CLAVES = [p["clave"] for m in CATALOGO for p in m["permisos"]]

_TODAS = set(CLAVES)
_SIN_PLANTILLAS = _TODAS - {"tareas.plantillas"}

DEFAULTS_POR_ROL = {
    "superadmin": set(_TODAS),
    "administrador": set(_TODAS),
    "moderador": set(_SIN_PLANTILLAS),
    "usuario": set(_SIN_PLANTILLAS),
    "tecnico": {"tareas.crear", "tareas.asignar"},
    "invitado": set(),
}


def _rol(rol):
    return str(rol or "").strip().lower()


def efectivos(rol, solo_lectura, overrides):
    rol = _rol(rol)
    if rol == "superadmin":
        return {c: True for c in CLAVES}
    if rol == "invitado" or solo_lectura:
        return {c: False for c in CLAVES}
    base = DEFAULTS_POR_ROL.get(rol, set())
    resultado = {c: c in base for c in CLAVES}
    for clave, valor in (overrides or {}).items():
        if clave in resultado:
            resultado[clave] = bool(valor)
    return resultado


def validar_cambios(rol_destino, solo_lectura_destino, cambios):
    rol = _rol(rol_destino)
    errores = []
    for clave, valor in (cambios or {}).items():
        if clave not in _TODAS:
            errores.append(f"Permiso desconocido: {clave}")
        elif rol == "superadmin" and not valor:
            errores.append(f"No se puede quitar {clave} a un superadmin")
        elif (rol == "invitado" or solo_lectura_destino) and valor:
            errores.append(f"No se puede dar {clave} a un invitado o cuenta de solo lectura")
    return errores
