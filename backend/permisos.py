from flask import jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from crm_security import es_solo_lectura
from permisos_core import CATALOGO, DEFAULTS_POR_ROL, efectivos, validar_cambios

ROLES_ADMIN = ("administrador", "superadmin")


_TABLA_LISTA = False


def asegurar_tabla_permisos(mysql):
    """Crea usuarios_permisos si falta. Idempotente; tras el primer exito no vuelve a tocar la BD."""
    global _TABLA_LISTA
    if _TABLA_LISTA:
        return
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS usuarios_permisos (
                idusuario TINYINT(4) NOT NULL,
                permiso VARCHAR(60) NOT NULL,
                permitido TINYINT(1) NOT NULL,
                actualizado_por TINYINT(4) NULL,
                actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                PRIMARY KEY (idusuario, permiso),
                CONSTRAINT fk_usuarios_permisos_usuario
                    FOREIGN KEY (idusuario) REFERENCES auth(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """)
        mysql.connection.commit()
        _TABLA_LISTA = True
    finally:
        cursor.close()


def _rol(fila):
    return str(fila.get("rol") or "").strip().lower()


def _overrides(cursor, idusuario):
    cursor.execute(
        "SELECT permiso, permitido FROM usuarios_permisos WHERE idusuario = %s",
        (int(idusuario),),
    )
    return {f["permiso"]: bool(f["permitido"]) for f in cursor.fetchall()}


def permisos_de(cursor, user_row):
    """Los llamadores deben invocar antes asegurar_tabla_permisos(mysql)."""
    return efectivos(
        _rol(user_row),
        es_solo_lectura(user_row),
        _overrides(cursor, user_row["id"]),
    )


def usuario_sesion(cursor):
    try:
        usuario_id = int(get_jwt_identity())
    except (TypeError, ValueError):
        return None
    cursor.execute(
        "SELECT id, `user`, fullname, rol, habilitado FROM auth WHERE id = %s LIMIT 1",
        (usuario_id,),
    )
    fila = cursor.fetchone()
    if not fila or not bool(fila.get("habilitado")):
        return None
    return fila


def _detalle(cursor, destino):
    rol = _rol(destino)
    solo_lectura = es_solo_lectura(destino)
    overrides = _overrides(cursor, destino["id"])
    valores = efectivos(rol, solo_lectura, overrides)
    base = DEFAULTS_POR_ROL.get(rol, set())
    editable = rol != "superadmin" and rol != "invitado" and not solo_lectura
    modulos = []
    for modulo in CATALOGO:
        permisos = [
            {
                "clave": p["clave"],
                "titulo": p["titulo"],
                "descripcion": p["descripcion"],
                "valor": valores[p["clave"]],
                "por_defecto": p["clave"] in base,
                "editable": editable,
            }
            for p in modulo["permisos"]
        ]
        modulos.append({
            "modulo": modulo["modulo"],
            "titulo": modulo["titulo"],
            "activos": sum(1 for p in permisos if p["valor"]),
            "total": len(permisos),
            "permisos": permisos,
        })
    return {
        "usuario": {"id": destino["id"], "fullname": destino.get("fullname"), "rol": rol},
        "modulos": modulos,
    }


def _destino(cursor, idusuario):
    cursor.execute(
        "SELECT id, `user`, fullname, rol, habilitado FROM auth WHERE id = %s LIMIT 1",
        (int(idusuario),),
    )
    return cursor.fetchone()


def registrar_rutas(app, mysql):
    @app.route("/api/permisos/mios", methods=["GET"])
    @jwt_required()
    def permisos_mios():
        asegurar_tabla_permisos(mysql)
        cursor = mysql.connection.cursor()
        try:
            usuario = usuario_sesion(cursor)
            if not usuario:
                return jsonify({"error": "Usuario no autorizado"}), 401
            return jsonify({"permisos": permisos_de(cursor, usuario)})
        finally:
            cursor.close()

    @app.route("/api/configuracion/permisos/<int:idusuario>", methods=["GET", "PUT"])
    @jwt_required()
    def permisos_usuario(idusuario):
        asegurar_tabla_permisos(mysql)
        cursor = mysql.connection.cursor()
        try:
            actual = usuario_sesion(cursor)
            if not actual or _rol(actual) not in ROLES_ADMIN:
                return jsonify({"error": "Se requiere permiso de administrador"}), 403
            destino = _destino(cursor, idusuario)
            if not destino:
                return jsonify({"error": "Usuario no encontrado"}), 404
            if request.method == "PUT":
                datos = request.get_json(silent=True) or {}
                cambios = datos.get("permisos")
                if not isinstance(cambios, dict) or any(
                    not isinstance(v, bool) for v in cambios.values()
                ):
                    return jsonify({"error": "permisos debe ser un objeto {clave: true|false}"}), 400
                errores = validar_cambios(_rol(destino), es_solo_lectura(destino), cambios)
                if errores:
                    return jsonify({"error": "; ".join(errores)}), 400
                for clave, valor in cambios.items():
                    cursor.execute(
                        """
                        INSERT INTO usuarios_permisos (idusuario, permiso, permitido, actualizado_por)
                        VALUES (%s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            permitido = VALUES(permitido),
                            actualizado_por = VALUES(actualizado_por)
                        """,
                        (int(idusuario), clave, 1 if valor else 0, int(actual["id"])),
                    )
                mysql.connection.commit()
            return jsonify(_detalle(cursor, destino))
        except Exception:
            mysql.connection.rollback()
            raise
        finally:
            cursor.close()
