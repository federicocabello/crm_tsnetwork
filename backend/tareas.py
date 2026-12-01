from datetime import datetime

from flask import jsonify, request
from flask_jwt_extended import jwt_required

from crm_security import es_solo_lectura
from permisos import asegurar_tabla_permisos, permisos_de, usuario_sesion
from tareas_core import (
    aplicar_estado,
    asignable,
    normalizar_contacto,
    puede_crear,
    puede_editar,
    validar_tarea,
)
from tareas_programadas import asegurar_tabla as asegurar_tabla_programadas

_TABLA_LISTA = False

_COLUMNAS_EDITABLES = (
    "titulo", "notas", "idcliente", "telefono", "direccion", "categoria",
    "prioridad", "estado", "asignado", "fecha_limite", "hora",
    "completada_en", "completada_por",
)
_TEXTO_OPCIONAL = ("notas", "telefono", "direccion")

_SELECT = """
    SELECT
        t.id AS id,
        t.titulo AS titulo,
        t.notas AS notas,
        t.idcliente AS idcliente,
        c.nombre AS cliente,
        CASE WHEN t.idcliente IS NULL THEN t.telefono ELSE (
            SELECT ci.telefono FROM citas ci
            WHERE ci.cliente = t.idcliente AND COALESCE(ci.eliminado, 0) = 0
            ORDER BY ci.dia DESC, ci.hora DESC, ci.id DESC LIMIT 1
        ) END AS telefono,
        CASE WHEN t.idcliente IS NULL THEN t.direccion ELSE (
            SELECT ci.domicilio FROM citas ci
            WHERE ci.cliente = t.idcliente AND COALESCE(ci.eliminado, 0) = 0
            ORDER BY ci.dia DESC, ci.hora DESC, ci.id DESC LIMIT 1
        ) END AS direccion,
        t.categoria AS categoria,
        t.prioridad AS prioridad,
        t.estado AS estado,
        t.asignado AS asignado,
        ua.fullname AS asignado_nombre,
        t.creador AS creador,
        uc.fullname AS creador_nombre,
        DATE_FORMAT(t.fecha_limite, '%%Y-%%m-%%d') AS fecha_limite,
        DATE_FORMAT(t.hora, '%%H:%%i') AS hora,
        DATE_FORMAT(t.completada_en, '%%Y-%%m-%%d %%H:%%i') AS completada_en
    FROM tareas t
    LEFT JOIN clientes c ON c.id = t.idcliente
    LEFT JOIN auth ua ON ua.id = t.asignado
    LEFT JOIN auth uc ON uc.id = t.creador
"""

_ORDEN = " ORDER BY (t.fecha_limite IS NULL), t.fecha_limite, t.hora, t.id"


def asegurar_tabla_tareas(mysql):
    """Crea la tabla tareas si falta. Idempotente; tras el primer exito no vuelve a tocar la BD."""
    global _TABLA_LISTA
    if _TABLA_LISTA:
        return
    asegurar_tabla_programadas(mysql)
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tareas (
                id INT AUTO_INCREMENT PRIMARY KEY,
                titulo VARCHAR(200) NOT NULL,
                notas TEXT NULL,
                idcliente INT(11) NULL,
                telefono VARCHAR(50) NULL,
                direccion VARCHAR(255) NULL,
                categoria ENUM('general', 'internet', 'camaras') NOT NULL DEFAULT 'general',
                prioridad ENUM('baja', 'normal', 'alta') NOT NULL DEFAULT 'normal',
                estado ENUM('pendiente', 'en_curso', 'hecha', 'cancelada') NOT NULL DEFAULT 'pendiente',
                asignado TINYINT(4) NOT NULL,
                creador TINYINT(4) NOT NULL,
                fecha_limite DATE NULL,
                hora TIME NULL,
                id_plantilla INT(11) NULL,
                fecha_generada DATE NULL,
                completada_en DATETIME NULL,
                completada_por TINYINT(4) NULL,
                creado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_tareas_asignado_estado_fecha (asignado, estado, fecha_limite),
                INDEX idx_tareas_idcliente (idcliente),
                UNIQUE KEY uq_tareas_plantilla_fecha (id_plantilla, fecha_generada),
                CONSTRAINT fk_tareas_cliente
                    FOREIGN KEY (idcliente) REFERENCES clientes(id) ON DELETE SET NULL,
                CONSTRAINT fk_tareas_asignado
                    FOREIGN KEY (asignado) REFERENCES auth(id),
                CONSTRAINT fk_tareas_creador
                    FOREIGN KEY (creador) REFERENCES auth(id),
                CONSTRAINT fk_tareas_plantilla
                    FOREIGN KEY (id_plantilla) REFERENCES tareas_programadas(id),
                CONSTRAINT fk_tareas_completada_por
                    FOREIGN KEY (completada_por) REFERENCES auth(id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        """)
        mysql.connection.commit()
        _TABLA_LISTA = True
    finally:
        cursor.close()


def _obtener(cursor, idtarea):
    cursor.execute(_SELECT + " WHERE t.id = %s LIMIT 1", (int(idtarea),))
    fila = cursor.fetchone()
    if fila:
        fila["origen"] = "tarea"
    return fila


def _asignable_id(cursor, idusuario):
    cursor.execute(
        "SELECT id, `user`, fullname, rol, habilitado FROM auth WHERE id = %s LIMIT 1",
        (int(idusuario),),
    )
    destino = cursor.fetchone()
    return bool(destino) and asignable(destino, es_solo_lectura(destino))


def _cliente_existe(cursor, idcliente):
    cursor.execute("SELECT id FROM clientes WHERE id = %s LIMIT 1", (int(idcliente),))
    return cursor.fetchone() is not None


def registrar_rutas(app, mysql):
    def _contexto():
        """Devuelve (cursor, usuario, permisos); usuario None si la sesion no es valida."""
        asegurar_tabla_permisos(mysql)
        asegurar_tabla_tareas(mysql)
        cursor = mysql.connection.cursor()
        try:
            usuario = usuario_sesion(cursor)
            permisos = permisos_de(cursor, usuario) if usuario else {}
        except Exception:
            cursor.close()
            raise
        return cursor, usuario, permisos

    @app.route("/api/tareas", methods=["GET"])
    @jwt_required()
    def tareas_listar():
        cursor, usuario, permisos = _contexto()
        try:
            if not usuario:
                return jsonify({"error": "Usuario no autorizado"}), 401
            if not permisos.get("tareas.acceso"):
                return jsonify({"error": "No tiene acceso al módulo de tareas"}), 403

            condiciones, params = [], []
            asignado = (request.args.get("asignado") or "").strip()
            if asignado:
                try:
                    params.append(int(asignado))
                except ValueError:
                    return jsonify({"error": "Asignado inválido"}), 400
                condiciones.append("t.asignado = %s")

            estado = (request.args.get("estado") or "abiertas").strip().lower()
            if estado == "abiertas":
                condiciones.append(
                    "(t.estado IN ('pendiente', 'en_curso') OR "
                    "(t.estado = 'hecha' AND t.completada_en >= DATE_SUB(NOW(), INTERVAL 7 DAY)))"
                )
            elif estado != "todas":
                if estado not in ("pendiente", "en_curso", "hecha", "cancelada"):
                    return jsonify({"error": "Estado inválido"}), 400
                condiciones.append("t.estado = %s")
                params.append(estado)

            for nombre, operador in (("desde", ">="), ("hasta", "<=")):
                valor = (request.args.get(nombre) or "").strip()
                if valor:
                    try:
                        datetime.strptime(valor, "%Y-%m-%d")
                    except ValueError:
                        return jsonify({"error": f"{nombre} debe tener formato AAAA-MM-DD"}), 400
                    condiciones.append(f"t.fecha_limite {operador} %s")
                    params.append(valor)

            q = (request.args.get("q") or "").strip()
            if q:
                patron = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                condiciones.append("(t.titulo LIKE %s OR t.notas LIKE %s OR c.nombre LIKE %s)")
                params.extend([patron, patron, patron])

            sql = _SELECT
            if condiciones:
                sql += " WHERE " + " AND ".join(condiciones)
            sql += _ORDEN + " LIMIT 500"
            cursor.execute(sql, tuple(params))
            filas = cursor.fetchall()
            for f in filas:
                f["origen"] = "tarea"
            return jsonify({"tareas": filas})
        finally:
            cursor.close()

    @app.route("/api/tareas/asignables", methods=["GET"])
    @jwt_required()
    def tareas_asignables():
        cursor, usuario, permisos = _contexto()
        try:
            if not usuario:
                return jsonify({"error": "Usuario no autorizado"}), 401
            if not (permisos.get("tareas.crear") or permisos.get("tareas.acceso")):
                return jsonify({"error": "No tiene acceso al módulo de tareas"}), 403
            cursor.execute(
                "SELECT id, `user`, fullname, rol, habilitado FROM auth "
                "WHERE habilitado = 1 ORDER BY fullname"
            )
            usuarios = [
                {"id": u["id"], "fullname": u["fullname"],
                 "rol": str(u["rol"] or "").strip().lower()}
                for u in cursor.fetchall()
                if asignable(u, es_solo_lectura(u))
                and (permisos.get("tareas.asignar") or u["id"] == usuario["id"])
            ]
            return jsonify({"usuarios": usuarios})
        finally:
            cursor.close()

    @app.route("/api/mis-tareas", methods=["GET"])
    @jwt_required()
    def mis_tareas():
        cursor, usuario, permisos = _contexto()
        try:
            if not usuario:
                return jsonify({"error": "Usuario no autorizado"}), 401
            yo = int(usuario["id"])
            cursor.execute(
                _SELECT + """
                WHERE t.asignado = %s
                  AND (t.estado IN ('pendiente', 'en_curso')
                       OR (t.estado = 'hecha' AND DATE(t.completada_en) = CURDATE()))
                """ + _ORDEN + " LIMIT 500",
                (yo,),
            )
            tareas = cursor.fetchall()
            for t in tareas:
                t["origen"] = "tarea"

            cursor.execute(
                """
                SELECT
                    citas.id AS idcita,
                    clientes.id AS idcliente,
                    clientes.nombre AS nombre,
                    DATE_FORMAT(citas.dia, '%%Y-%%m-%%d') AS dia,
                    DATE_FORMAT(citas.hora, '%%H:%%i') AS hora,
                    DATE_FORMAT(citas.hora, '%%h:%%i %%p') AS hora_format,
                    citas.notas AS notas,
                    auth.id AS idagente,
                    auth.fullname AS fullname,
                    citas.tipo AS tipo,
                    citas.estado AS idestado,
                    citas_estados.estado AS estado,
                    citas_estados.color AS color,
                    citas.telefono AS telefono,
                    citas.domicilio AS direccion
                FROM citas
                JOIN clientes ON clientes.id = citas.cliente
                JOIN auth ON auth.id = citas.asignado
                JOIN citas_estados ON citas_estados.id = citas.estado
                WHERE citas.asignado = %s
                  AND citas.estado <> 9
                  AND COALESCE(citas.eliminado, 0) = 0
                ORDER BY citas.dia DESC, citas.hora DESC
                LIMIT 500
                """,
                (yo,),
            )
            citas = cursor.fetchall()
            return jsonify({"tareas": tareas, "citas": citas})
        finally:
            cursor.close()

    @app.route("/api/tareas", methods=["POST"])
    @jwt_required()
    def tareas_crear():
        cursor, usuario, permisos = _contexto()
        try:
            if not usuario:
                return jsonify({"error": "Usuario no autorizado"}), 401
            datos = request.get_json(silent=True)
            if not isinstance(datos, dict):
                return jsonify({"error": "Cuerpo JSON inválido"}), 400
            limpio, errores = validar_tarea(datos, parcial=False)
            if errores:
                return jsonify({"error": "; ".join(errores)}), 400
            yo = int(usuario["id"])
            motivo = puede_crear(yo, limpio["asignado"], permisos)
            if motivo:
                return jsonify({"error": motivo}), 403
            if not _asignable_id(cursor, limpio["asignado"]):
                return jsonify({"error": "El usuario indicado no se puede asignar"}), 400

            limpio, error = normalizar_contacto(limpio, {})
            if error:
                return jsonify({"error": error}), 400
            idcliente = limpio.get("idcliente")
            if idcliente is not None and not _cliente_existe(cursor, idcliente):
                return jsonify({"error": "Cliente inválido"}), 400

            cursor.execute(
                """
                INSERT INTO tareas
                    (titulo, notas, idcliente, telefono, direccion, categoria, prioridad,
                     asignado, creador, fecha_limite, hora)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    limpio["titulo"],
                    limpio.get("notas") or None,
                    idcliente,
                    limpio.get("telefono") or None,
                    limpio.get("direccion") or None,
                    limpio.get("categoria", "general"),
                    limpio.get("prioridad", "normal"),
                    limpio["asignado"],
                    yo,
                    limpio.get("fecha_limite"),
                    limpio.get("hora"),
                ),
            )
            nuevo_id = cursor.lastrowid
            mysql.connection.commit()
            return jsonify({"tarea": _obtener(cursor, nuevo_id)}), 201
        except Exception:
            mysql.connection.rollback()
            raise
        finally:
            cursor.close()

    @app.route("/api/tareas/<int:idtarea>", methods=["PATCH"])
    @jwt_required()
    def tareas_editar(idtarea):
        cursor, usuario, permisos = _contexto()
        try:
            if not usuario:
                return jsonify({"error": "Usuario no autorizado"}), 401
            actual = _obtener(cursor, idtarea)
            if not actual:
                return jsonify({"error": "Tarea no encontrada"}), 404
            datos = request.get_json(silent=True)
            if not isinstance(datos, dict):
                return jsonify({"error": "Cuerpo JSON inválido"}), 400
            limpio, errores = validar_tarea(datos, parcial=True)
            if errores:
                return jsonify({"error": "; ".join(errores)}), 400
            yo = int(usuario["id"])
            motivo = puede_editar(yo, actual, limpio, permisos)
            if motivo:
                return jsonify({"error": motivo}), 403
            if "asignado" in limpio and limpio["asignado"] != actual["asignado"] \
                    and not _asignable_id(cursor, limpio["asignado"]):
                return jsonify({"error": "El usuario indicado no se puede asignar"}), 400
            if limpio.get("idcliente") is not None and not _cliente_existe(cursor, limpio["idcliente"]):
                return jsonify({"error": "Cliente inválido"}), 400

            limpio, error = normalizar_contacto(limpio, actual)
            if error:
                return jsonify({"error": error}), 400
            cambios = aplicar_estado(
                limpio, yo, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), actual.get("estado")
            )
            campos = [c for c in _COLUMNAS_EDITABLES if c in cambios]
            if campos:
                sets = ", ".join(f"{c} = %s" for c in campos)
                valores = [
                    None if (c in _TEXTO_OPCIONAL and cambios[c] == "") else cambios[c]
                    for c in campos
                ]
                cursor.execute(
                    f"UPDATE tareas SET {sets} WHERE id = %s",
                    tuple(valores) + (int(idtarea),),
                )
                mysql.connection.commit()
            return jsonify({"tarea": _obtener(cursor, idtarea)}), 200
        except Exception:
            mysql.connection.rollback()
            raise
        finally:
            cursor.close()
