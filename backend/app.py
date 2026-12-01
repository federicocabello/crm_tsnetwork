from flask import Flask, jsonify, send_file, send_from_directory
from flask_mysqldb import MySQL
from dotenv import load_dotenv
from flask_jwt_extended import JWTManager, get_jwt, get_jwt_identity, jwt_required
import io, os, re, json, html, unicodedata, secrets, urllib.request, threading
from flask_cors import CORS
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT, TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from tareas_programadas import asegurar_tabla as asegurar_tabla_tareas_programadas
from tareas_programadas import normalizar_rango as normalizar_rango_tareas
from tareas_programadas import obtener_ocurrencias as obtener_ocurrencias_tareas
from tareas_programadas_routes import registrar_rutas as registrar_rutas_tareas_programadas
from facturacion_routes import registrar_rutas as registrar_rutas_facturacion
from permisos import registrar_rutas as registrar_rutas_permisos
from tareas import registrar_rutas as registrar_rutas_tareas


PRODUCTOS_SIN_TAXAS = {
    "dia de trabajo",
    "dia de trabajo c/ayudante",
    "dia de trabajo con ayudante",
    "distancia",
    "mano de obra",
}


def es_producto_sin_taxas(descripcion):
    texto = unicodedata.normalize("NFKD", str(descripcion or ""))
    texto = "".join(caracter for caracter in texto if not unicodedata.combining(caracter))
    texto = re.sub(r"\s+", " ", texto.casefold()).strip()
    texto = re.sub(r"\s*/\s*", "/", texto)
    return texto in PRODUCTOS_SIN_TAXAS

load_dotenv()

app = Flask(__name__)
FRONTEND_DIST_DIR = os.path.abspath(
    os.path.join(app.root_path, "..", "frontend", "dist")
)
#CORS(app, resources={r"/api/*": {"origins": "http://localhost:5174"}}, supports_credentials=True)
CORS(
    app,
    resources={
        r"/api/*": {"origins": "http://localhost:5179"},
        r"/uploads/*": {"origins": "http://localhost:5179"}
    },
    supports_credentials=True,
    allow_headers=["Content-Type", "Authorization"],
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)

app.config["MYSQL_HOST"] = os.getenv("DB_HOST")
app.config["MYSQL_USER"] = os.getenv("DB_USER")
app.config["MYSQL_PASSWORD"] = os.getenv("DB_PASSWORD")
app.config["MYSQL_DB"] = os.getenv("DB_NAME")
app.config["MYSQL_PORT"] = int(os.getenv("DB_PORT", 3306))
app.config["MYSQL_UNIX_SOCKET"] = None
app.config["MYSQL_CURSORCLASS"] = "DictCursor"
JWT_SECRET_KEY = (os.getenv("JWT_SECRET_KEY") or "").strip()
if not JWT_SECRET_KEY:
    raise RuntimeError("JWT_SECRET_KEY debe estar configurado en el entorno")
app.config["JWT_SECRET_KEY"] = JWT_SECRET_KEY
app.config["JWT_VERIFY_SUB"] = False
try:
    JWT_ACCESS_TOKEN_HOURS = max(int(os.getenv("JWT_ACCESS_TOKEN_HOURS", "8")), 1)
except ValueError:
    JWT_ACCESS_TOKEN_HOURS = 8
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=JWT_ACCESS_TOKEN_HOURS)
jwt = JWTManager(app)

mysql = MySQL(app)
registrar_rutas_tareas_programadas(app, mysql)
registrar_rutas_permisos(app, mysql)
registrar_rutas_tareas(app, mysql)
registrar_rutas_facturacion(app, mysql)

def procesar_sms_optin(mysql_conn, cliente_id, cita_id, hoja_id, tipo, optin_name, optin_phone, optin_service, optin_promo, request_obj):
    """
    Registra la autorización de opt-in SMS (10DLC) en la base de datos y
    la sincroniza de forma asíncrona con el endpoint optin.php (FusionPBX).
    """
    try:
        nombre = (optin_name or "").strip()
        telefono = (optin_phone or "").strip()
        if not nombre or not telefono:
            return

        digits = re.sub(r"\D", "", telefono)
        if len(digits) == 11 and digits.startswith("1"):
            digits = digits[1:]
        if len(digits) != 10:
            return

        service_bool = bool(optin_service)
        promo_bool = bool(optin_promo)

        ip = (
            request_obj.headers.get("CF-Connecting-IP")
            or request_obj.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            or request_obj.remote_addr
            or ""
        )
        user_agent = (request_obj.headers.get("User-Agent") or "")[:300]

        txt = []
        if service_bool:
            txt.append(
                "SERVICE: I agree to receive text messages from TS Network (REHDER INVESTMENT LLC) at the mobile number provided about my service, installation and appointment confirmations, technical support, service outages, and billing and payment reminders. Message frequency varies. Msg & data rates may apply. Reply STOP to opt out at any time, or HELP for help. Consent is not a condition of purchase."
            )
        if promo_bool:
            txt.append(
                "PROMO: I also agree to receive occasional promotional text messages from TS Network about internet and security camera plans. Message frequency varies. Msg & data rates may apply. Reply STOP to opt out. Consent is not a condition of purchase."
            )
        consent_text = "\n".join(txt)

        cursor = mysql_conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS clientes_sms_optin (
                id INT AUTO_INCREMENT PRIMARY KEY,
                cliente_id INT NULL,
                cita_id INT NULL,
                hoja_id INT NULL,
                tipo VARCHAR(50) NOT NULL,
                nombre VARCHAR(150) NOT NULL,
                telefono VARCHAR(30) NOT NULL,
                consent_service TINYINT(1) NOT NULL DEFAULT 1,
                consent_promo TINYINT(1) NOT NULL DEFAULT 0,
                consent_text TEXT NOT NULL,
                ip VARCHAR(50) NULL,
                user_agent VARCHAR(300) NULL,
                fecha DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_cliente (cliente_id),
                INDEX idx_cita (cita_id),
                INDEX idx_telefono (telefono)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """
        )
        cursor.execute(
            """
            INSERT INTO clientes_sms_optin 
            (cliente_id, cita_id, hoja_id, tipo, nombre, telefono, consent_service, consent_promo, consent_text, ip, user_agent, fecha)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """,
            (
                cliente_id,
                cita_id,
                hoja_id,
                tipo,
                nombre,
                digits,
                1 if service_bool else 0,
                1 if promo_bool else 0,
                consent_text,
                ip,
                user_agent,
            ),
        )
        cursor.close()

        def _sync_optin():
            try:
                payload = json.dumps(
                    {
                        "name": nombre,
                        "phone": digits,
                        "service": service_bool,
                        "promo": promo_bool,
                    }
                ).encode("utf-8")
                target_url = os.getenv("OPTIN_API_URL", "https://app.txsales.net/optin.php")
                req = urllib.request.Request(
                    target_url,
                    data=payload,
                    headers={
                        "Content-Type": "application/json",
                        "Origin": "https://tsnetwork.us",
                        "User-Agent": user_agent or "CRM-TSNetwork",
                    },
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    pass
            except Exception as sync_err:
                print(f"[Optin Sync Warning] Error al sincronizar con optin.php: {sync_err}")

        threading.Thread(target=_sync_optin, daemon=True).start()

    except Exception as e:
        print(f"[Optin Error] Fallo al procesar opt-in: {e}")

def table_has_column(table_name, column_name):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT COUNT(*) AS cantidad
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
              AND TABLE_NAME = %s
              AND COLUMN_NAME = %s
            """,
            (table_name, column_name)
        )
        row = cursor.fetchone() or {}
        return int(row.get("cantidad") or 0) > 0
    finally:
        cursor.close()

def normalizar_fecha_mysql(valor):
    if valor is None:
        return None

    if isinstance(valor, datetime):
        return valor.date().isoformat()

    texto = str(valor).strip()
    if not texto or not re.search(r"[1-9]", texto):
        return None

    formatos = (
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
    )
    for formato in formatos:
        try:
            return datetime.strptime(texto.rstrip("Z"), formato).date().isoformat()
        except ValueError:
            continue

    try:
        return parsedate_to_datetime(texto).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return None

from flask import jsonify, request
from flask_jwt_extended import create_access_token

ROLES_ADMINISTRACION = {"administrador", "superadmin"}
PREFIJOS_PASSWORD_HASH = ("scrypt:", "pbkdf2:")


def password_esta_hasheado(valor):
    texto = str(valor or "")
    return texto.startswith(PREFIJOS_PASSWORD_HASH) and texto.count("$") == 2


def verificar_password_guardado(password_guardado, password_recibido):
    guardado = str(password_guardado or "")
    recibido = str(password_recibido or "")
    if password_esta_hasheado(guardado):
        try:
            return check_password_hash(guardado, recibido), False
        except (TypeError, ValueError):
            return False, False
    return secrets.compare_digest(guardado, recibido), True


def obtener_usuario_actual():
    try:
        usuario_id = int(get_jwt_identity())
    except (TypeError, ValueError):
        return None

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "SELECT id, rol, habilitado FROM auth WHERE id = %s LIMIT 1",
            (usuario_id,),
        )
        usuario = cursor.fetchone()
        if not usuario or not bool(usuario.get("habilitado")):
            return None
        usuario["rol"] = str(usuario.get("rol") or "").strip().lower()
        return usuario
    finally:
        cursor.close()


def usuario_actual_es_admin():
    usuario = obtener_usuario_actual()
    return bool(usuario and usuario["rol"] in ROLES_ADMINISTRACION)


def usuario_actual_puede_acceder(usuario_id):
    usuario = obtener_usuario_actual()
    return bool(
        usuario
        and (
            int(usuario["id"]) == int(usuario_id)
            or usuario["rol"] in ROLES_ADMINISTRACION
        )
    )

@app.route("/api/me", methods=["GET", "OPTIONS"])
@jwt_required()
def me():
    if request.method == "OPTIONS":
        return '', 204  # Responde correctamente a la solicitud OPTIONS

    claims = get_jwt()
    user = claims.get("user") or get_jwt_identity()

    if user:
        return jsonify({"user": user}), 200  # Devuelve los datos del usuario
    else:
        return jsonify({"msg": "No autorizado"}), 401  # Si el token es inválido

@app.get("/api/usuarios")
@jwt_required()
def get_usuarios():
    cursor = mysql.connection.cursor()
    cursor.execute(
        "SELECT id, `user`, fullname, rol, habilitado FROM auth ORDER BY fullname"
    )
    usuarios = cursor.fetchall()
    cursor.close()
    return jsonify(usuarios), 200

@app.post("/api/login")
def login():
    body = request.get_json(silent=True) or {}
    username = (body.get("user") or "").strip()
    password = body.get("password") or ""

    if not username or not password:
        return jsonify({"error": "Faltan credenciales"}), 400

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT id, `user`, `password`, fullname, rol, habilitado
        FROM auth
        WHERE `user` = %s
        LIMIT 1
    """, (username,))
    row = cur.fetchone()
    if not row:
        cur.close()
        return jsonify({"error": "Usuario o contraseña incorrectos"}), 401

    if not bool(row.get("habilitado")):
        cur.close()
        return jsonify({"error": "Usuario deshabilitado"}), 403

    password_valido, migrar_password = verificar_password_guardado(
        row.get("password"),
        password,
    )
    if not password_valido:
        cur.close()
        return jsonify({"error": "Usuario o contraseña incorrectos"}), 401

    if migrar_password:
        cur.execute(
            "UPDATE auth SET `password` = %s WHERE id = %s",
            (generate_password_hash(password), row["id"]),
        )
        mysql.connection.commit()
    cur.close()

    user_payload = {
        "id": row["id"],
        "user": row.get("user"),
        "fullname": row.get("fullname"),
        "rol": row.get("rol"),
        "habilitado": bool(row.get("habilitado")),
    }

    token = create_access_token(
        identity=str(user_payload["id"]),
        additional_claims={"user": user_payload},
    )
    return jsonify({"access_token": token, "user": user_payload})

@app.get("/api/configuracion")
@jwt_required()
def configuracion():
    cursor = mysql.connection.cursor()
    cursor.execute(
        "SELECT id, `user`, fullname, rol, habilitado FROM auth ORDER BY id DESC"
    )
    usuarios = cursor.fetchall()
    cursor.execute("SELECT * FROM citas_estados ORDER BY estado;")
    citas_estados = cursor.fetchall()
    
    cursor.close()

    return jsonify({"usuarios": usuarios, "citas_estados": citas_estados}), 200

def generar_username(fullname: str) -> str:
    if not fullname:
        return ""

    partes = fullname.strip().lower().split()

    if len(partes) == 1:
        return partes[0][0]

    nombre = partes[0]
    apellidos = "".join(partes[1:])

    return nombre[0] + apellidos

@app.post("/api/configuracion/nuevo-usuario")
@jwt_required()
def configuracion_nuevo_usuario():
    data = request.get_json(silent=True) or {}
    if not usuario_actual_es_admin():
        return jsonify({"error": "No autorizado"}), 403
    fullname = (data.get("fullname") or "").strip().upper()
    if not fullname:
        return jsonify({"error": "Nombre requerido"}), 400
    username = generar_username(fullname)
    password_temporal = secrets.token_urlsafe(12)
    cursor = mysql.connection.cursor()
    cursor.execute("INSERT INTO auth (`user`, `password`, fullname, rol, habilitado) VALUES (%s, %s, %s, %s, %s)", (username, generate_password_hash(password_temporal), fullname, "invitado", 1))
    mysql.connection.commit()
    cursor.close()
    msg = f"Usuario creado con éxito.\n\nUsuario: {username}\nContraseña temporal: {password_temporal}\nGuarda esta contraseña ahora; no volverá a mostrarse. El usuario se creó con rol de invitado."
    return jsonify({"msg": msg}), 201

@app.post("/api/configuracion/gestion-de-usuarios")
@jwt_required()
def configuracion_gestion_de_usuarios():
    acciones = ["user", "password", "fullname", "rol", "habilitado"]
    data = request.get_json(silent=True) or {}
    if not usuario_actual_es_admin():
        return jsonify({"error": "No autorizado"}), 403

    accion = data.get("accion")
    nuevo = data.get("nuevo")
    ident = data.get("ident")
    if not isinstance(accion, int) or accion < 0 or accion >= len(acciones):
        return jsonify({"error": "Acción inválida"}), 400
    if not ident or nuevo is None or str(nuevo).strip() == "":
        return jsonify({"error": "Faltan datos"}), 400

    if acciones[accion] == "habilitado":
        if nuevo == "true":
            nuevo = 1
        else:           
            nuevo = 0
    elif acciones[accion] == "password":
        nuevo = generate_password_hash(str(nuevo))
    elif acciones[accion] == "rol":
        nuevo = str(nuevo).strip().lower()
        if nuevo not in {"invitado", "usuario", "moderador", "administrador", "superadmin", "tecnico"}:
            return jsonify({"error": "Rol inválido"}), 400

    cursor = mysql.connection.cursor()
    cursor.execute(
        f"UPDATE auth SET {acciones[accion]} = %s WHERE id = %s",
        (nuevo, ident)
    )
    mysql.connection.commit()
    cursor.close()

    return jsonify({"msg": "Usuario modificado con éxito."}), 201

@app.post("/api/reclutamiento/postular")
def reclutamiento_postular():
    data = request.get_json(silent=True) or {}
    nombre = (data.get("nombre") or "").strip()
    email = (data.get("email") or "").strip().lower()
    telefono = (data.get("telefono") or "").strip()
    direccion = (data.get("direccion") or "").strip()
    experiencia = (data.get("experiencia") or "").strip()
    respuestas = data.get("respuestas") or {}

    if not nombre or not email or not telefono or not direccion:
        return jsonify({"error": "Faltan datos obligatorios"}), 400

    if not isinstance(respuestas, (dict, list)) or not respuestas:
        return jsonify({"error": "Debes completar la prueba tecnica"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO postulaciones_tecnicos
                (nombre, email, telefono, direccion, experiencia, respuestas)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (nombre, email, telefono, direccion, experiencia, json.dumps(respuestas)),
        )
        mysql.connection.commit()
        return jsonify({"msg": "Postulacion enviada correctamente", "id": cursor.lastrowid}), 201
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/reclutamiento/postulaciones")
def reclutamiento_postulaciones():
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT
                p.id,
                p.nombre,
                p.email,
                p.telefono,
                p.direccion,
                p.experiencia,
                p.respuestas,
                p.estado,
                p.comentarios,
                p.tecnico_usuario_id,
                DATE_FORMAT(p.fecha_postulacion, '%Y-%m-%d %H:%i') AS fecha_postulacion,
                DATE_FORMAT(p.fecha_evaluacion, '%Y-%m-%d %H:%i') AS fecha_evaluacion,
                a.user AS tecnico_user,
                a.fullname AS tecnico_fullname
            FROM postulaciones_tecnicos p
            LEFT JOIN auth a ON a.id = p.tecnico_usuario_id
            ORDER BY p.fecha_postulacion DESC
            """
        )
        postulaciones = cursor.fetchall()

        for postulacion in postulaciones:
            respuestas = postulacion.get("respuestas")
            if isinstance(respuestas, str):
                try:
                    postulacion["respuestas"] = json.loads(respuestas)
                except Exception:
                    postulacion["respuestas"] = {}

        return jsonify(postulaciones), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/reclutamiento/postulaciones/<int:postulacion_id>/evaluar")
@jwt_required()
def reclutamiento_evaluar_postulacion(postulacion_id):
    if not usuario_actual_es_admin():
        return jsonify({"error": "No autorizado"}), 403
    data = request.get_json(silent=True) or {}
    estado = (data.get("estado") or "").strip()
    comentarios = (data.get("comentarios") or "").strip()
    username = (data.get("user") or data.get("username") or "").strip()
    password = (data.get("password") or "").strip()

    if estado not in {"aprobado", "rechazado"}:
        return jsonify({"error": "Estado invalido"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT * FROM postulaciones_tecnicos WHERE id = %s LIMIT 1", (postulacion_id,))
        postulacion = cursor.fetchone()

        if not postulacion:
            return jsonify({"error": "Postulacion no encontrada"}), 404

        tecnico_usuario_id = postulacion.get("tecnico_usuario_id")

        if estado == "aprobado" and not tecnico_usuario_id:
            if not username or not password:
                return jsonify({"error": "Usuario y contrasena requeridos para contratar"}), 400

            cursor.execute("SELECT id FROM auth WHERE `user` = %s LIMIT 1", (username,))
            if cursor.fetchone():
                return jsonify({"error": "El usuario ya existe"}), 409

            cursor.execute(
                """
                INSERT INTO auth (`user`, `password`, fullname, rol, habilitado)
                VALUES (%s, %s, %s, 'tecnico', 1)
                """,
                (username, generate_password_hash(password), postulacion.get("nombre")),
            )
            tecnico_usuario_id = cursor.lastrowid

        cursor.execute(
            """
            UPDATE postulaciones_tecnicos
            SET estado = %s,
                comentarios = %s,
                tecnico_usuario_id = %s,
                fecha_evaluacion = NOW()
            WHERE id = %s
            """,
            (estado, comentarios, tecnico_usuario_id, postulacion_id),
        )

        mysql.connection.commit()
        return jsonify({"msg": "Postulacion evaluada correctamente", "tecnico_usuario_id": tecnico_usuario_id}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/tecnico/videos-vistos")
@jwt_required()
def tecnico_videos_vistos():
    tecnico_usuario_id = get_jwt_identity()
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "SELECT video_id FROM tecnicos_videos_vistos WHERE tecnico_usuario_id = %s",
            (tecnico_usuario_id,),
        )
        videos = [row["video_id"] for row in cursor.fetchall()]
        return jsonify({"videos_vistos": videos}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/tecnico/marcar-video-visto")
@jwt_required()
def tecnico_marcar_video_visto():
    tecnico_usuario_id = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    video_id = (data.get("video_id") or "").strip()

    if not video_id:
        return jsonify({"error": "video_id requerido"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO tecnicos_videos_vistos (tecnico_usuario_id, video_id)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE visto_en = visto_en
            """,
            (tecnico_usuario_id, video_id),
        )
        mysql.connection.commit()
        return jsonify({"msg": "Video marcado como visto", "video_id": video_id}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/configuracion/usuarios/<int:usuario_id>/archivos")
@jwt_required()
def get_usuario_archivos(usuario_id):
    if not usuario_actual_puede_acceder(usuario_id):
        return jsonify({"error": "No autorizado"}), 403
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT * FROM usuarios_archivos WHERE usuario = %s", (usuario_id,))
    archivos = cursor.fetchall()
    cursor.close()
    return jsonify(archivos), 200

@app.post("/api/configuracion/usuarios/<int:usuario_id>/archivos")
@jwt_required()
def upload_usuario_archivo(usuario_id):
    if not usuario_actual_puede_acceder(usuario_id):
        return jsonify({"error": "No autorizado"}), 403
    if "archivo" not in request.files:
        return jsonify({"msg": "No se encontró archivo"}), 400
    
    file = request.files["archivo"]
    if file.filename == "":
        return jsonify({"msg": "Ningún archivo seleccionado"}), 400
    
    original = secure_filename(file.filename)
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S_")
    directorio = timestamp + original
    
    save_path = os.path.join(app.root_path, "uploads", "usuarios", directorio)
    file.save(save_path)
    
    cursor = mysql.connection.cursor()
    cursor.execute(
        "INSERT INTO usuarios_archivos (usuario, original, directorio) VALUES (%s, %s, %s)",
        (usuario_id, original, directorio)
    )
    mysql.connection.commit()
    cursor.close()
    
    return jsonify({"msg": "Archivo subido correctamente"}), 201

@app.delete("/api/configuracion/usuarios/archivos/<int:archivo_id>")
@jwt_required()
def delete_usuario_archivo(archivo_id):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT usuario, directorio FROM usuarios_archivos WHERE id = %s", (archivo_id,))
    row = cursor.fetchone()

    if row and not usuario_actual_puede_acceder(row["usuario"]):
        cursor.close()
        return jsonify({"error": "No autorizado"}), 403
    
    if row:
        directorio = row["directorio"]
        file_path = os.path.join(app.root_path, "uploads", "usuarios", directorio)
        if os.path.exists(file_path):
            os.remove(file_path)
            
        cursor.execute("DELETE FROM usuarios_archivos WHERE id = %s", (archivo_id,))
        mysql.connection.commit()
    
    cursor.close()
    return jsonify({"msg": "Archivo eliminado con éxito"}), 200

@app.get("/uploads/usuarios/<path:filename>")
def get_upload_usuario(filename):
    return send_from_directory(os.path.join(app.root_path, "uploads", "usuarios"), filename)

@app.get("/api/clientes/buscar")
def buscar_clientes():
    q = request.args.get("q", "").strip()

    if not q:
        return jsonify([]), 200

    cursor = mysql.connection.cursor()
    try:
        like = f"%{q}%"
        cursor.execute("""
            SELECT clientes.id, clientes.nombre, citas.telefono, citas.domicilio
            FROM clientes
            JOIN citas ON citas.cliente = clientes.id
            WHERE clientes.nombre LIKE %s
               OR citas.telefono LIKE %s
            ORDER BY clientes.nombre ASC
            LIMIT 10
        """, (like, like))
        clientes = cursor.fetchall()
        return jsonify(clientes), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/inicio")
def inicio():
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, fullname FROM auth WHERE habilitado = 1 ORDER BY fullname;")
    usuarios = cursor.fetchall()
    cursor.execute("""
                   SELECT 
                        citas.id AS idcita,
                        clientes.id AS idcliente,
                        clientes.nombre AS nombre,
                        DATE_FORMAT(citas.dia, '%Y-%m-%d') AS dia,
                        DATE_FORMAT(citas.hora, '%H:%i') AS hora,
                        DATE_FORMAT(citas.hora, '%h:%i %p') AS hora_format,
                        citas.notas AS notas,
                        auth.id AS idagente,
                        auth.fullname AS fullname,
                        citas.tipo AS tipo,
                        citas.estado AS idestado,
                        COALESCE(citas.eliminado, 0) AS eliminado,
                        COALESCE(citas.soporte_finalizado, 0) AS soporte_finalizado,
                        citas_estados.estado AS estado,
                        citas_estados.color AS color,
                        citas.telefono AS telefono,
                        citas.domicilio AS direccion,
                        hojas.id AS idhoja,
                        (
                            SELECT h_cotizacion.id
                            FROM hojas h_cotizacion
                            WHERE h_cotizacion.cita = citas.id
                              AND EXISTS (
                                  SELECT 1 FROM hojas_productos hp_cotizacion
                                  WHERE hp_cotizacion.hoja = h_cotizacion.id
                              )
                            ORDER BY h_cotizacion.id DESC
                            LIMIT 1
                        ) AS idcotizacion,
                        hojas.tipo AS tipo_hoja,
                        CASE 
                            WHEN hojas.id IS NOT NULL THEN 1
                            ELSE 0
                        END AS tiene_hoja,
                        CASE
                            WHEN EXISTS (
                                SELECT 1
                                FROM hojas h_cotizacion
                                JOIN hojas_productos hp_cotizacion ON hp_cotizacion.hoja = h_cotizacion.id
                                WHERE h_cotizacion.cita = citas.id
                            ) THEN 1
                            ELSE 0
                        END AS tiene_cotizacion,
                        hojas_inspeccion.id AS idinspeccion,
                        CASE 
                            WHEN hojas_inspeccion.id IS NOT NULL THEN 1
                            ELSE 0
                        END AS tiene_inspeccion
                    FROM citas
                    JOIN clientes ON clientes.id = citas.cliente
                    JOIN auth ON auth.id = citas.asignado
                    JOIN citas_estados ON citas_estados.id = citas.estado
                    LEFT JOIN hojas ON hojas.cita = citas.id
                    LEFT JOIN hojas_inspeccion ON hojas_inspeccion.cita = citas.id
                    ORDER BY citas.dia ASC, citas.hora ASC, citas.id ASC;
                   """)
    citas = cursor.fetchall()
    cursor.execute("SELECT * FROM citas_estados;")
    citas_estados = cursor.fetchall()
    cursor.execute("SELECT dia FROM citas GROUP BY dia ORDER BY dia DESC;")
    dias = cursor.fetchall()
    try:
        asegurar_tabla_tareas_programadas(mysql)
        desde_tareas, hasta_tareas = normalizar_rango_tareas(
            request.args.get("desde"),
            request.args.get("hasta"),
        )
        tareas_programadas = obtener_ocurrencias_tareas(
            cursor, desde_tareas, hasta_tareas
        )
    except Exception as error:
        print("Error cargando tareas programadas en agenda:", error)
        tareas_programadas = []
    cursor.execute("""
        SELECT
            pagos_cuotas.id AS idcuota,
            pagos.id AS idpago,
            clientes.id AS idcliente,
            clientes.nombre AS cliente,
            citas.id AS idcita,
            pagos_cuotas.monto AS monto,
            pagos_cuotas.interes AS interes,
            DATE_FORMAT(pagos_cuotas.vencimiento, '%Y-%m-%d') AS vencimiento,
            DATEDIFF(pagos_cuotas.vencimiento, CURDATE()) AS dias
        FROM pagos_cuotas
        JOIN pagos ON pagos.id = pagos_cuotas.pago
        JOIN clientes ON clientes.id = pagos.cliente
        LEFT JOIN citas ON citas.id = pagos.cita
        WHERE pagos_cuotas.pagado = 0
          AND pagos_cuotas.vencimiento <= DATE_ADD(CURDATE(), INTERVAL 5 DAY)
        ORDER BY pagos_cuotas.vencimiento ASC, clientes.nombre ASC;
    """)
    cuotas_alertas = cursor.fetchall()
    cursor.close()
    
    return jsonify({
        "usuarios": usuarios,
        "citas": citas,
        "tareas_programadas": tareas_programadas,
        "citas_estados": citas_estados,
        "dias": dias,
        "cuotas_alertas": cuotas_alertas,
    }), 200

@app.get("/api/tareas/registros")
def tareas_registros():
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("""
            SELECT 
                citas.id AS idcita,
                clientes.id AS idcliente,
                clientes.nombre AS nombre,
                DATE_FORMAT(citas.dia, '%Y-%m-%d') AS dia,
                DATE_FORMAT(citas.hora, '%H:%i') AS hora,
                DATE_FORMAT(citas.hora, '%h:%i %p') AS hora_format,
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
            ORDER BY citas.dia DESC, citas.hora DESC;
        """)
        registros = cursor.fetchall()

        cursor.execute("SELECT * FROM citas_estados ORDER BY estado;")
        estados = cursor.fetchall()

        cursor.execute("SELECT id, fullname FROM auth WHERE habilitado = 1 ORDER BY fullname;")
        usuarios = cursor.fetchall()

        return jsonify({
            "registros": registros,
            "estados": estados,
            "usuarios": usuarios,
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/citas_preguntas/<int:id_cita>")
def obtener_preguntas_respuestas(id_cita):
    cursor = mysql.connection.cursor()
    
    try:
        cursor.execute("""
            SELECT pregunta, respuesta
            FROM citas_preguntas
            WHERE cita = %s
        """, (id_cita,))
        
        preguntas_respuestas = cursor.fetchall()
        
        return jsonify(preguntas_respuestas), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    
    finally:
        cursor.close()

@app.post("/api/nuevo-registro/speech")
@jwt_required()
def nuevo_registro_speech():
    data = request.get_json(silent=True) or {}
    filtro = data.get("filtro")
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT id, titulo, descripcion, img, seccion, orden FROM speech WHERE seccion = %s ORDER BY orden;", (filtro,))
    rows = cursor.fetchall()
    cursor.close()
    return jsonify(rows), 200

@app.post("/api/nuevo-registro/speech/sync")
@jwt_required()
def sync_speech():
    data = request.get_json(silent=True) or {}
    usuario = obtener_usuario_actual()
    if not usuario or usuario["rol"] not in {"moderador", "administrador", "superadmin"}:
        return jsonify({"error": "No autorizado"}), 403

    seccion = (data.get("seccion") or data.get("filtro") or "").strip()
    items = data.get("items") or data.get("speeches") or []
    deleted_ids = data.get("deletedSpeech") or []

    if not seccion:
        return jsonify({"error": "Falta 'seccion'"}), 400

    cur = mysql.connection.cursor()

    # 1) borrar eliminados
    try:
        if deleted_ids:
            deleted_ids = [int(x) for x in deleted_ids if str(x).isdigit()]
            if deleted_ids:
                placeholders = ",".join(["%s"] * len(deleted_ids))
                cur.execute(f"DELETE FROM speech WHERE id IN ({placeholders}) AND seccion=%s", (*deleted_ids, seccion))

        # 2) upsert (insert nuevos / update existentes)
        for s in items:
            sid = s.get("id")
            titulo = (s.get("titulo") or "").strip()
            descripcion = s.get("descripcion") or ""
            img = s.get("img") or ""
            orden = int(s.get("orden") or 0)
            
            if not sid or isinstance(sid, str):
                cur.execute("""
                    INSERT INTO speech (titulo, descripcion, img, seccion, orden)
                    VALUES (%s, %s, %s, %s, %s)
                """, (titulo, descripcion, img, seccion, orden))
            else:
                # UPDATE existente
                cur.execute("""
                    UPDATE speech
                    SET titulo=%s, descripcion=%s, img=%s, orden=%s
                    WHERE id=%s AND seccion=%s
                """, (titulo, descripcion, img, orden, sid, seccion))

        mysql.connection.commit()
        cur.close()
        return jsonify(), 200

    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cur.close()

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "pdf", "docx", "xlsx", "txt"}
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg"}

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def allowed_image_file(file):
    filename = file.filename or ""
    extension_ok = "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS
    mimetype_ok = (file.mimetype or "").lower() in {
        "image/png", "image/jpeg", "image/jpg", "image/gif",
        "image/webp", "image/heic", "image/heif"
    }
    # Accept if either extension OR mimetype is valid (camera photos may lack extension)
    return extension_ok or mimetype_ok

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
FRONTEND_UPLOADS_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend", "uploads"))
COMPROBANTES_UPLOADS_DIR = os.path.join(FRONTEND_UPLOADS_DIR, "comprobantes")
UPLOAD_FOLDER = os.getenv("UPLOADS_DIR") or UPLOADS_DIR

@app.route('/uploads/<path:filename>')
def serve_file(filename):
    backend_file = os.path.abspath(os.path.join(UPLOADS_DIR, filename))
    frontend_file = os.path.abspath(os.path.join(FRONTEND_UPLOADS_DIR, filename))

    if backend_file.startswith(os.path.abspath(UPLOADS_DIR)) and os.path.isfile(backend_file):
        return send_from_directory(UPLOADS_DIR, filename)

    if frontend_file.startswith(os.path.abspath(FRONTEND_UPLOADS_DIR)) and os.path.isfile(frontend_file):
        return send_from_directory(FRONTEND_UPLOADS_DIR, filename)

    return send_from_directory(UPLOADS_DIR, filename)

@app.post("/api/comprobantes/<int:id_cita>")
def subir_comprobante_pago(id_cita):
    archivo = request.files.get("comprobante")
    comprobante_anterior = (request.form.get("comprobanteAnterior") or "").strip()

    if not archivo:
        return jsonify({"error": "No se envio ningun comprobante"}), 400

    nombre_original = archivo.filename or ""
    if not allowed_file(nombre_original):
        return jsonify({"error": "Tipo de archivo no permitido"}), 400

    nombre_seguro = secure_filename(nombre_original)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    nombre_final = f"{timestamp}_{nombre_seguro}"
    carpeta = os.path.join(COMPROBANTES_UPLOADS_DIR, f"cita_{id_cita}")
    os.makedirs(carpeta, exist_ok=True)

    ruta_guardado = os.path.join(carpeta, nombre_final)
    archivo.save(ruta_guardado)

    prefijo_permitido = f"/uploads/comprobantes/cita_{id_cita}/"
    if comprobante_anterior.startswith(prefijo_permitido):
        ruta_relativa = comprobante_anterior.replace("/uploads/", "", 1)
        ruta_anterior = os.path.abspath(os.path.join(FRONTEND_UPLOADS_DIR, ruta_relativa))
        carpeta_comprobantes = os.path.abspath(COMPROBANTES_UPLOADS_DIR)
        if ruta_anterior.startswith(carpeta_comprobantes) and os.path.isfile(ruta_anterior):
            os.remove(ruta_anterior)

    directorio = f"/uploads/comprobantes/cita_{id_cita}/{nombre_final}"
    return jsonify({"comprobante": directorio, "original": nombre_original}), 200

@app.post("/api/citas/<int:id_cita>/archivos")
def subir_archivos_cita(id_cita):
    archivos = request.files.getlist("archivos")

    if not archivos:
        return jsonify({"error": "No se enviaron archivos"}), 400

    carpeta = os.path.join(UPLOAD_FOLDER, f"cita_{id_cita}")
    os.makedirs(carpeta, exist_ok=True)  # Creamos la carpeta si no existe

    cursor = mysql.connection.cursor()

    try:
        for archivo in archivos:
            nombre_original = archivo.filename
            nombre_seguro = secure_filename(nombre_original)

            # Generamos un nombre único para el archivo
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            nombre_final = f"{timestamp}_{nombre_seguro}"

            # Ruta de almacenamiento en el backend
            ruta_guardado = os.path.join(carpeta, nombre_final)
            archivo.save(ruta_guardado)

            # Ruta accesible desde la web
            directorio = f"/uploads/cita_{id_cita}/{nombre_final}"

            # Guardar el archivo en la base de datos
            cursor.execute("""
                INSERT INTO citas_archivos (cita, original, directorio)
                VALUES (%s, %s, %s)
            """, (id_cita, nombre_original, directorio))

        mysql.connection.commit()

        return jsonify({"msg": "Archivos subidos correctamente"}), 200

    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        cursor.close()

@app.get("/api/citas/<int:id_cita>/archivos")
def obtener_archivos_cita(id_cita):
    cursor = mysql.connection.cursor()

    try:
        cursor.execute("""
            SELECT id, original, directorio
            FROM citas_archivos
            WHERE cita = %s
            ORDER BY id DESC
        """, (id_cita,))

        archivos = cursor.fetchall()

        return jsonify(archivos), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        cursor.close()
        
@app.delete("/api/citas/archivos/<int:id_archivo>")
def eliminar_archivo_cita(id_archivo):
    cursor = mysql.connection.cursor()

    try:
        cursor.execute("""
            SELECT directorio
            FROM citas_archivos
            WHERE id = %s
        """, (id_archivo,))

        archivo = cursor.fetchone()

        if not archivo:
            return jsonify({"error": "Archivo no encontrado"}), 404

        directorio = archivo["directorio"]

        # Convertir la ruta relativa a la ruta absoluta
        ruta_relativa = directorio.lstrip("/")
        ruta_fisica = os.path.join(os.getcwd(), ruta_relativa)

        # Eliminar archivo físicamente
        if os.path.exists(ruta_fisica):
            os.remove(ruta_fisica)

        # Eliminar el registro de la base de datos
        cursor.execute("""
            DELETE FROM citas_archivos
            WHERE id = %s
        """, (id_archivo,))

        mysql.connection.commit()

        return jsonify({"msg": "Archivo eliminado correctamente"}), 200

    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        cursor.close()
        
@app.post("/api/nuevo-registro/guardar")
def nuevo_registro_guardar():
    data = request.get_json(silent=True) or {}
    datos = data.get("datos")
    telefono = re.sub(r'\D', '', datos["telefono"])
    current_user = data.get("user")["id"]
    tipo_cita = "internet" if data.get("tipoRegistro") == "internet" else "camarasdesdecero"
    estado_cita = data.get("estadoCita") if data.get("tipoRegistro") == "internet" and data.get("estadoCita") else 1
    cursor = mysql.connection.cursor()
    cursor.execute(
        """
        SELECT clientes.id, clientes.nombre
        FROM clientes
        JOIN citas ON citas.cliente = clientes.id
        WHERE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(citas.telefono, ' ', ''), '-', ''), '(', ''), ')', ''), '+', '') = %s
        LIMIT 1
        """,
        (telefono,),
    )
    cliente_existente = cursor.fetchone()
    if cliente_existente:
        cursor.close()
        return jsonify({
            "error": "El número de teléfono ya está registrado",
            "cliente": cliente_existente,
        }), 409
    cursor.execute("INSERT INTO clientes (nombre, email, fecha, agente) VALUES (%s, %s, now(), %s)", (datos["nombre"].strip().upper(), datos["email"].strip().lower(), current_user))
    id_cliente = cursor.lastrowid
    cursor.execute("INSERT INTO citas (cliente, dia, hora, creador, tipo, estado, asignado, notas, telefono, domicilio) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", (id_cliente, datos["fecha"], data.get("hora"), current_user, tipo_cita, estado_cita, datos["asignado"], data.get("notas").strip(), telefono, datos["direccion"].strip().upper()))
    id_cita = cursor.lastrowid
    
    preguntas = data.get("preguntas")
    if preguntas:
        for pregunta, respuesta in preguntas.items():
            if respuesta not in [None, ""]:
                cursor.execute("INSERT INTO citas_preguntas (cita, pregunta, respuesta) VALUES (%s, %s, %s)", (id_cita, pregunta, respuesta))

    presupuesto = data.get("presupuesto")
    if presupuesto:
        cursor.execute("INSERT INTO hojas (cita, tipo, descuento) VALUES (%s, 'instalación', %s)", (id_cita, max(float(presupuesto.get("descuento", 0) or 0), 0) if isinstance(presupuesto, dict) else 0))
        id_hoja = cursor.lastrowid
        
        productos_insert = []
        for producto, info in presupuesto.get("productos", presupuesto).items():
            productos_insert.append((
                id_hoja,
                int(producto),
                int(info["cantidad"]),
                float(info["precioFinal"])
            ))

        cursor.executemany(
            """
            INSERT INTO hojas_productos (hoja, producto, cantidad, precio_final)
            VALUES (%s, %s, %s, %s)
            """,
            productos_insert
        )
        guardar_version_cotizacion(cursor, id_hoja, current_user, "Cotización creada")
    mysql.connection.commit()
    cursor.close()
    return jsonify({"status": "ok", "id_cita": id_cita}), 200

@app.post("/api/nuevo-registro/camaras/tiene/nuevo")
def nuevo_registro_camaras_tiene_nuevo():
    data = request.get_json(silent=True) or {}
    datos = data.get("datos")
    telefono = re.sub(r'\D', '', datos["telefono"])
    current_user = data.get("user")["id"]
    
    cursor = mysql.connection.cursor()
    cursor.execute(
        """
        SELECT clientes.id, clientes.nombre
        FROM clientes
        JOIN citas ON citas.cliente = clientes.id
        WHERE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(citas.telefono, ' ', ''), '-', ''), '(', ''), ')', ''), '+', '') = %s
        LIMIT 1
        """,
        (telefono,),
    )
    cliente_existente = cursor.fetchone()
    if cliente_existente:
        cursor.close()
        return jsonify({
            "error": "El número de teléfono ya está registrado",
            "cliente": cliente_existente,
        }), 409
    cursor.execute("INSERT INTO clientes (nombre, email, fecha, agente) VALUES (%s, %s, now(), %s)", (datos["nombre"].strip().upper(), datos["email"].strip().lower(), current_user))
    id_cliente = cursor.lastrowid
    
    tipo = 'camaras-tiene-nuevo-'+data.get("opcionTipoInstalacion")
    cursor.execute("INSERT INTO citas (cliente, dia, hora, creador, tipo, estado, asignado, notas, telefono, domicilio) VALUES (%s, %s, %s, %s, %s, 1, %s, %s, %s, %s)", (id_cliente, datos["fecha"], data.get("hora"), current_user, tipo, datos["asignado"], data.get("notas").strip(), telefono, datos["direccion"].strip().upper()))
    id_cita = cursor.lastrowid
    
    if tipo == "camaras-tiene-nuevo-instalacion":
        preguntas = data.get("preguntas")
        if preguntas:
            for pregunta, respuesta in preguntas.items():
                if respuesta not in [None, ""]:
                    cursor.execute("INSERT INTO citas_preguntas (cita, pregunta, respuesta) VALUES (%s, %s, %s)", (id_cita, pregunta, respuesta))
        
        presupuesto = data.get("presupuesto")
        if presupuesto:
            cursor.execute("INSERT INTO hojas (cita, tipo, descuento) VALUES (%s, 'instalación', %s)", (id_cita, max(float(presupuesto.get("descuento", 0) or 0), 0) if isinstance(presupuesto, dict) else 0))
            id_hoja = cursor.lastrowid
            
            productos_insert = []
            for producto, info in presupuesto.get("productos", presupuesto).items():
                productos_insert.append((
                    id_hoja,
                    int(producto),
                    int(info["cantidad"]),
                    float(info["precioFinal"])
                ))

            cursor.executemany(
                """
                INSERT INTO hojas_productos (hoja, producto, cantidad, precio_final)
                VALUES (%s, %s, %s, %s)
                """,
                productos_insert
            )
            guardar_version_cotizacion(cursor, id_hoja, current_user, "Cotización creada")
            
    mysql.connection.commit()
    cursor.close()

    return jsonify({"status": "ok"})

@app.get("/api/clientes/buscar-telefono")
def buscar_telefono():
    telefono = re.sub(r"\D", "", request.args.get("telefono") or "")
    if not telefono:
        return jsonify({"error": "Número de teléfono no proporcionado"}), 400

    cursor = mysql.connection.cursor()
    cursor.execute(
        """
        SELECT clientes.id, clientes.nombre
        FROM clientes
        JOIN citas ON citas.cliente = clientes.id
        WHERE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(citas.telefono, ' ', ''), '-', ''), '(', ''), ')', ''), '+', '') = %s
        LIMIT 1
        """,
        (telefono,),
    )
    cliente = cursor.fetchone()
    
    cursor.close()
    
    if cliente:
        return jsonify({"existe": True, "cliente": cliente}), 200
    else:
        return jsonify({"existe": False}), 200

@app.post("/api/nuevo-registro/camaras/tiene/existente")
@jwt_required()
def nuevo_registro_camaras_tiene_existente():
    data = request.get_json(silent=True) or {}
    datos = data.get("datos") or {}
    cliente = data.get("clienteSeleccionado") or {}
    current_user = usuario_id_cotizacion()
    if not current_user:
        return jsonify({"error": "La sesión no contiene un usuario válido. Inicia sesión nuevamente."}), 401
    if not cliente.get("id") or not datos.get("fecha") or not data.get("hora"):
        return jsonify({"error": "Selecciona un cliente, la fecha y la hora de la visita."}), 400
    es_internet = data.get("tipoRegistro") == "internet"
    opcion = data.get("opcionTipoInstalacion")
    if not es_internet and opcion not in ("instalacion", "soporte"):
        return jsonify({"error": "Selecciona instalación o soporte."}), 400
    telefono = re.sub(r'\D', '', str(cliente.get("telefono") or ""))
    tipo = "internet" if es_internet else 'camaras-tiene-existente-' + opcion
    estado_cita = data.get("estadoCita") if data.get("tipoRegistro") == "internet" and data.get("estadoCita") else 1
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("INSERT INTO citas (cliente, dia, hora, creador, tipo, estado, asignado, notas, telefono, domicilio) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", (cliente["id"], datos["fecha"], data.get("hora"), current_user, tipo, estado_cita, datos.get("asignado") or current_user, (data.get("notas") or "").strip(), telefono, (cliente.get("domicilio") or "").strip().upper()))
        id_cita = cursor.lastrowid
        if tipo == "camaras-tiene-existente-instalacion":
            for pregunta, respuesta in (data.get("preguntas") or {}).items():
                if respuesta not in [None, ""]:
                    cursor.execute("INSERT INTO citas_preguntas (cita, pregunta, respuesta) VALUES (%s, %s, %s)", (id_cita, pregunta, respuesta))
            presupuesto = data.get("presupuesto")
            if presupuesto:
                cursor.execute("INSERT INTO hojas (cita, tipo, descuento) VALUES (%s, 'instalación', %s)", (id_cita, max(float(presupuesto.get("descuento", 0) or 0), 0)))
                id_hoja = cursor.lastrowid
                productos_insert = [
                    (id_hoja, int(producto), int(info["cantidad"]), float(info["precioFinal"]))
                    for producto, info in presupuesto.get("productos", presupuesto).items()
                    if int(info["cantidad"]) > 0
                ]
                cursor.executemany(
                    "INSERT INTO hojas_productos (hoja, producto, cantidad, precio_final) VALUES (%s, %s, %s, %s)",
                    productos_insert,
                )
                guardar_version_cotizacion(cursor, id_hoja, current_user, "Cotización creada")
        mysql.connection.commit()
        return jsonify({"status": "ok", "id_cita": id_cita}), 201
    except (TypeError, ValueError, KeyError, AttributeError):
        mysql.connection.rollback()
        app.logger.exception("Datos inválidos al registrar cliente existente")
        return jsonify({"error": "Revisa los datos del formulario y las cantidades y precios del presupuesto."}), 400
    except Exception:
        mysql.connection.rollback()
        app.logger.exception("Error al registrar cliente existente")
        return jsonify({"error": "No se pudo guardar el registro. Revisa el registro del servidor para conocer la causa."}), 500
    finally:
        cursor.close()

@app.post("/api/configuracion/nuevo-estado")
@jwt_required()
def configuracion_nuevo_estado():
    if not usuario_actual_es_admin():
        return jsonify({"error": "No autorizado"}), 403
    data = request.get_json(silent=True) or {}
    cursor = mysql.connection.cursor()
    cursor.execute("INSERT INTO citas_estados (estado, color) VALUES (%s, '#383838')", (data.get("estado").strip().upper(),))
    mysql.connection.commit()
    cursor.close()
    return jsonify({"msg": "Estado de cita creado con éxito."}), 201

@app.post("/api/configuracion/nuevo-color-estado")
@jwt_required()
def configuracion_nuevo_color_estado():
    if not usuario_actual_es_admin():
        return jsonify({"error": "No autorizado"}), 403
    data = request.get_json(silent=True) or {}
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE citas_estados SET color = %s WHERE id = %s", (data.get("color"), data.get("idestado")))
    mysql.connection.commit()
    cursor.close()
    return jsonify({"msg": "Color actualizado con éxito."}), 201

@app.post("/api/configuracion/nuevo-nombre-estado")
@jwt_required()
def configuracion_nuevo_nombre_estado():
    if not usuario_actual_es_admin():
        return jsonify({"error": "No autorizado"}), 403
    data = request.get_json(silent=True) or {}
    estado = (data.get("estado") or "").strip().upper()
    idestado = data.get("idestado")

    if not estado or not idestado:
        return jsonify({"error": "Faltan datos"}), 400

    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE citas_estados SET estado = %s WHERE id = %s", (estado, idestado))
    mysql.connection.commit()
    cursor.close()
    return jsonify({"msg": "Estado actualizado correctamente."}), 200

@app.post("/api/agenda/cambiar-hora")
def agenda_cambiar_hora():
    data = request.get_json(silent=True) or {}
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE citas SET hora = %s WHERE id = %s", (data.get("nuevaHora"), data.get("idcita")))
    mysql.connection.commit()
    cursor.close()
    return jsonify(), 201

@app.post("/api/agenda/cambiar-estado")
def agenda_cambiar_estado():
    data = request.get_json(silent=True) or {}
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE citas SET estado = %s WHERE id = %s", (data.get("nuevoEstado"), data.get("idcita")))
    mysql.connection.commit()
    cursor.close()
    return jsonify(), 201


@app.post("/api/agenda/cambiar-asignado")
def agenda_cambiar_asignado():
    data = request.get_json(silent=True) or {}
    id_cita = data.get("idcita")
    nuevo_asignado = data.get("nuevoAsignado")

    if not id_cita or not nuevo_asignado:
        return jsonify({"error": "Faltan datos"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "SELECT id FROM auth WHERE id = %s AND habilitado = 1",
            (nuevo_asignado,),
        )
        if not cursor.fetchone():
            return jsonify({"error": "Agente no disponible"}), 404

        cursor.execute(
            "UPDATE citas SET asignado = %s WHERE id = %s",
            (nuevo_asignado, id_cita),
        )
        if cursor.rowcount == 0:
            mysql.connection.rollback()
            return jsonify({"error": "Cita no encontrada"}), 404

        mysql.connection.commit()
        return jsonify({"msg": "Agente asignado actualizado"}), 200
    except Exception as error:
        mysql.connection.rollback()
        return jsonify({"error": str(error)}), 500
    finally:
        cursor.close()


def usuario_actual_es_superadmin(cursor):
    claims = get_jwt()
    identidad = get_jwt_identity()
    usuario_claim = claims.get("user")

    if isinstance(usuario_claim, dict):
        usuario_id = usuario_claim.get("id")
    elif isinstance(identidad, dict):
        usuario_id = identidad.get("id")
    else:
        usuario_id = identidad

    try:
        usuario_id = int(usuario_id)
    except (TypeError, ValueError):
        return False

    cursor.execute(
        "SELECT rol FROM auth WHERE id = %s AND habilitado = 1",
        (usuario_id,),
    )
    usuario = cursor.fetchone()
    return bool(
        usuario
        and str(usuario.get("rol") or "").strip().lower() == "superadmin"
    )


@app.get("/api/productos")
@jwt_required(optional=True)
def get_productos():
    categoria = (request.args.get("categoria") or "todos").strip().lower()
    if categoria not in {"internet", "camaras", "todos"}:
        return jsonify({"error": "Categoria invalida"}), 400

    cursor = mysql.connection.cursor()
    es_superadmin = usuario_actual_es_superadmin(cursor)
    condiciones = []
    parametros = []

    if categoria != "todos":
        condiciones.append("LOWER(TRIM(categoria)) IN (%s, 'ambos')")
        parametros.append(categoria)
    if not es_superadmin:
        condiciones.append("COALESCE(habilitado, 1) = 1")

    consulta = "SELECT * FROM productos"
    if condiciones:
        consulta += " WHERE " + " AND ".join(condiciones)
    consulta += " ORDER BY descrip"
    cursor.execute(consulta, tuple(parametros))
    query_productos = cursor.fetchall()
    productos = [
        {
            "id": producto["id"],
            "descrip": producto["descrip"],
            "precio": float(producto["precio"]),
            "stock": producto["stock"],
            "categoria": (producto.get("categoria") or "ambos").strip().lower(),
            "habilitado": bool(producto.get("habilitado", 1)),
            "sin_taxas": es_producto_sin_taxas(producto["descrip"]),
        }
        for producto in query_productos
    ]

    cursor.close()
    return jsonify(productos), 200


@app.patch("/api/productos/<int:id_producto>/habilitado")
@jwt_required()
def cambiar_estado_producto(id_producto):
    data = request.get_json(silent=True) or {}
    habilitado = data.get("habilitado")
    if not isinstance(habilitado, bool):
        return jsonify({"error": "El estado habilitado debe ser booleano"}), 400

    cursor = mysql.connection.cursor()
    try:
        if not usuario_actual_es_superadmin(cursor):
            return jsonify({"error": "Solo un superadmin puede cambiar el estado de un producto"}), 403

        cursor.execute(
            "UPDATE productos SET habilitado = %s WHERE id = %s",
            (1 if habilitado else 0, id_producto),
        )
        if cursor.rowcount == 0:
            cursor.execute("SELECT id FROM productos WHERE id = %s", (id_producto,))
            if not cursor.fetchone():
                return jsonify({"error": "Producto no encontrado"}), 404

        mysql.connection.commit()
        estado = "habilitado" if habilitado else "deshabilitado"
        return jsonify({"msg": f"Producto {estado} correctamente"}), 200
    except Exception as error:
        mysql.connection.rollback()
        return jsonify({"error": str(error)}), 500
    finally:
        cursor.close()

@app.put("/api/productos/<int:id_producto>")
def actualizar_producto(id_producto):
    data = request.get_json(silent=True) or {}
    descrip = data.get("descrip")
    precio = data.get("precio")
    stock = data.get("stock")
    categoria = (data.get("categoria") or "ambos").strip().lower()

    if categoria not in {"internet", "camaras", "ambos"}:
        return jsonify({"error": "Categoria invalida"}), 400
    
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            UPDATE productos 
            SET descrip = %s, precio = %s, stock = %s, categoria = %s
            WHERE id = %s
            """,
            (descrip, precio, stock, categoria, id_producto)
        )
        mysql.connection.commit()
        return jsonify({"msg": "Producto actualizado correctamente"}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/productos")
def crear_producto():
    data = request.get_json(silent=True) or {}
    descrip = data.get("descrip")
    precio = data.get("precio")
    stock = data.get("stock")
    categoria = (data.get("categoria") or "ambos").strip().lower()
    
    if not descrip or precio is None or stock is None:
        return jsonify({"error": "Faltan datos"}), 400
    if categoria not in {"internet", "camaras", "ambos"}:
        return jsonify({"error": "Categoria invalida"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO productos (descrip, precio, stock, categoria)
            VALUES (%s, %s, %s, %s)
            """,
            (descrip, precio, stock, categoria)
        )
        mysql.connection.commit()
        return jsonify({"msg": "Producto creado correctamente"}), 201
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.delete("/api/productos/<int:id_producto>")
def eliminar_producto(id_producto):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("DELETE FROM productos WHERE id = %s", (id_producto,))
        mysql.connection.commit()
        return jsonify({"msg": "Producto eliminado correctamente"}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

def usuario_id_cotizacion():
    claims = get_jwt()
    usuario = claims.get("user") or get_jwt_identity()
    if isinstance(usuario, dict):
        return usuario.get("id")
    try:
        return int(usuario) if usuario is not None else None
    except (TypeError, ValueError):
        return None


def aplicar_precio_base_servicios(productos):
    """Normaliza servicios sin impuestos ni margen; conserva precios sin catálogo."""
    for item in productos:
        nombre = item.get("nombre", item.get("nombre_producto", item.get("descrip")))
        if es_producto_sin_taxas(nombre) and item.get("precio_base") is not None:
            item["precio_final"] = round(
                float(item["precio_base"]) * float(item.get("cantidad") or 0), 2
            )


def guardar_version_cotizacion(cursor, id_hoja, creado_por=None, comentario=None):
    cursor.execute(
        """
        SELECT
            hp.producto,
            p.descrip AS nombre_producto,
            p.precio AS precio_base,
            hp.cantidad,
            hp.precio_final
        FROM hojas_productos hp
        JOIN productos p ON p.id = hp.producto
        WHERE hp.hoja = %s
        ORDER BY hp.id
        """,
        (id_hoja,),
    )
    productos = cursor.fetchall()
    if not productos:
        return None

    aplicar_precio_base_servicios(productos)
    for item in productos:
        if es_producto_sin_taxas(item["nombre_producto"]):
            cursor.execute(
                "UPDATE hojas_productos SET precio_final = %s WHERE hoja = %s AND producto = %s",
                (item["precio_final"], id_hoja, item["producto"]),
            )

    cursor.execute("SELECT COALESCE(descuento, 0) AS descuento FROM hojas WHERE id = %s", (id_hoja,))
    hoja = cursor.fetchone() or {}
    descuento = max(float(hoja.get("descuento") or 0), 0)
    subtotal = sum(float(item.get("precio_final") or 0) for item in productos)
    total = max(subtotal - descuento, 0)

    cursor.execute(
        "SELECT COALESCE(MAX(version), 0) + 1 AS siguiente FROM cotizaciones_versiones WHERE hoja_id = %s",
        (id_hoja,),
    )
    version = int(cursor.fetchone()["siguiente"])
    cursor.execute(
        """
        INSERT INTO cotizaciones_versiones
            (hoja_id, version, subtotal, descuento, total, creado_por, comentario)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (id_hoja, version, subtotal, descuento, total, creado_por, comentario),
    )
    id_version = cursor.lastrowid
    cursor.executemany(
        """
        INSERT INTO cotizaciones_versiones_productos
            (version_id, producto_id, nombre_producto, cantidad, precio_final)
        VALUES (%s, %s, %s, %s, %s)
        """,
        [
            (
                id_version,
                item["producto"],
                item["nombre_producto"],
                int(item["cantidad"] or 0),
                float(item["precio_final"] or 0),
            )
            for item in productos
        ],
    )
    return version


@app.get("/api/cotizaciones/<int:id_hoja>/historial")
@jwt_required()
def historial_cotizacion(id_hoja):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT
                cv.id,
                cv.version,
                cv.subtotal,
                cv.descuento,
                cv.total,
                cv.comentario,
                DATE_FORMAT(cv.creado_en, '%%m/%%d/%%Y %%h:%%i %%p') AS creado_en,
                COALESCE(a.fullname, 'Usuario no disponible') AS creado_por
            FROM cotizaciones_versiones cv
            LEFT JOIN auth a ON a.id = cv.creado_por
            WHERE cv.hoja_id = %s
            ORDER BY cv.version DESC
            """,
            (id_hoja,),
        )
        versiones = cursor.fetchall()
        for version in versiones:
            cursor.execute(
                """
                SELECT cvp.producto_id, cvp.nombre_producto, cvp.cantidad, cvp.precio_final,
                       p.precio AS precio_base
                FROM cotizaciones_versiones_productos cvp
                LEFT JOIN productos p ON p.id = cvp.producto_id
                WHERE cvp.version_id = %s
                ORDER BY cvp.id
                """,
                (version["id"],),
            )
            version["productos"] = cursor.fetchall()
            aplicar_precio_base_servicios(version["productos"])
            version["subtotal"] = round(sum(float(item.get("precio_final") or 0) for item in version["productos"]), 2)
            version["total"] = max(version["subtotal"] - max(float(version.get("descuento") or 0), 0), 0)
        return jsonify({"versiones": versiones}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.delete("/api/cotizaciones/<int:id_hoja>/versiones/<int:id_version>")
@jwt_required()
def eliminar_version_cotizacion(id_hoja, id_version):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT id, version
            FROM cotizaciones_versiones
            WHERE id = %s AND hoja_id = %s
            """,
            (id_version, id_hoja),
        )
        version = cursor.fetchone()
        if not version:
            return jsonify({"error": "Version de cotizacion no encontrada"}), 404

        cursor.execute(
            "DELETE FROM cotizaciones_versiones WHERE id = %s AND hoja_id = %s",
            (id_version, id_hoja),
        )
        mysql.connection.commit()
        return jsonify({
            "msg": "Version eliminada correctamente",
            "version": version["version"],
        }), 200
    except Exception as error:
        mysql.connection.rollback()
        return jsonify({"error": str(error)}), 500
    finally:
        cursor.close()

def moneda_pdf(valor):
    return f"${float(valor or 0):,.2f}"


@app.post("/api/cotizaciones/<int:id_hoja>/pdf")
@jwt_required()
def generar_pdf_cotizacion(id_hoja):
    data = request.get_json(silent=True) or {}
    version_id = data.get("version_id")
    tipo = data.get("tipo", "cliente")  # "cliente" o "empresa"
    if version_id is not None:
        try:
            version_id = int(version_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Version de cotizacion invalida"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT h.id, h.cita, COALESCE(h.descuento, 0) AS descuento,
                   DATE_FORMAT(c.dia, '%%m/%%d/%%Y') AS fecha_cita,
                   c.telefono, c.domicilio, cl.nombre AS cliente, cl.email
            FROM hojas h
            JOIN citas c ON c.id = h.cita
            JOIN clientes cl ON cl.id = c.cliente
            WHERE h.id = %s
            """,
            (id_hoja,),
        )
        cotizacion = cursor.fetchone()
        if not cotizacion:
            return jsonify({"error": "Cotizacion no encontrada"}), 404

        cursor.execute(
            """
            SELECT p.descrip AS nombre, p.precio AS precio_base, hp.cantidad, hp.precio_final
            FROM hojas_productos hp
            JOIN productos p ON p.id = hp.producto
            WHERE hp.hoja = %s
            ORDER BY hp.id
            """,
            (id_hoja,),
        )
        productos = cursor.fetchall()
        if not productos:
            return jsonify({"error": "La cotizacion no tiene productos"}), 400

        if version_id is None:
            subtotal = sum(float(item.get("precio_final") or 0) for item in productos)
            descuento = max(float(cotizacion.get("descuento") or 0), 0)
            total = max(subtotal - descuento, 0)
        else:
            cursor.execute(
                """
                SELECT id, subtotal, descuento, total
                FROM cotizaciones_versiones
                WHERE id = %s AND hoja_id = %s
                """,
                (version_id, id_hoja),
            )
            version = cursor.fetchone()
            if not version:
                return jsonify({"error": "Version de cotizacion no encontrada"}), 404

            cursor.execute(
                """
                SELECT cvp.nombre_producto AS nombre, p.precio AS precio_base,
                       cvp.cantidad, cvp.precio_final
                FROM cotizaciones_versiones_productos cvp
                LEFT JOIN productos p ON p.id = cvp.producto_id
                WHERE cvp.version_id = %s
                ORDER BY cvp.id
                """,
                (version["id"],),
            )
            productos = cursor.fetchall()
            if not productos:
                return jsonify({"error": "La version no tiene productos"}), 400

            subtotal = float(version.get("subtotal") or 0)
            descuento = max(float(version.get("descuento") or 0), 0)
            total = float(version.get("total") or 0)

        aplicar_precio_base_servicios(productos)
        subtotal = round(sum(float(item.get("precio_final") or 0) for item in productos), 2)
        total = max(subtotal - descuento, 0)

        nombre_archivo = f"cotizacion_{id_hoja}{'_empresa' if tipo == 'empresa' else ''}.pdf"
        pdf_buffer = io.BytesIO()

        documento = SimpleDocTemplate(
            pdf_buffer, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
            topMargin=16 * mm, bottomMargin=16 * mm,
            title=f"Cotizacion {id_hoja}", author="TS Network",
        )
        estilos = getSampleStyleSheet()
        estilos.add(ParagraphStyle(name="Derecha", parent=estilos["Normal"], alignment=TA_RIGHT))
        estilos.add(ParagraphStyle(name="Centro", parent=estilos["Normal"], alignment=TA_CENTER))
        estilos.add(ParagraphStyle(name="TextoBlanco", parent=estilos["Normal"], textColor=colors.white))
        estilos.add(ParagraphStyle(name="TextoBlancoDerecha", parent=estilos["Derecha"], textColor=colors.white))
        estilos.add(ParagraphStyle(name="TextoBlancoCentro", parent=estilos["Centro"], textColor=colors.white))
        contenido = []
        logo = os.path.abspath(os.path.join(app.root_path, "..", "frontend", "public", "logo_tsnetwork_black.png"))
        encabezado_izq = Image(logo, width=52 * mm, height=22 * mm) if os.path.isfile(logo) else Paragraph("<b>TS NETWORK</b>", estilos["Title"])

        tipo_doc_label = "COTIZACION INTERNA" if tipo == "empresa" else "COTIZACION"
        encabezado_der = Paragraph(
            f"<b>{tipo_doc_label}</b><br/>N. {id_hoja:06d}<br/>Emision: {datetime.now().strftime('%m/%d/%Y')}",
            estilos["Derecha"],
        )
        encabezado = Table([[encabezado_izq, encabezado_der]], colWidths=[105 * mm, 65 * mm])
        encabezado.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 2, colors.HexColor("#f97316")), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
        contenido.extend([encabezado, Spacer(1, 8 * mm)])

        datos_cliente = [
            [Paragraph("<b>DATOS DEL CLIENTE</b>", estilos["Normal"]), ""],
            [Paragraph(f"<b>Cliente:</b> {html.escape(str(cotizacion.get('cliente') or '-'))}", estilos["Normal"]), Paragraph(f"<b>Telefono:</b> {html.escape(str(cotizacion.get('telefono') or '-'))}", estilos["Normal"])],
            [Paragraph(f"<b>Email:</b> {html.escape(str(cotizacion.get('email') or '-'))}", estilos["Normal"]), Paragraph(f"<b>Visita:</b> {cotizacion.get('fecha_cita') or '-'}", estilos["Normal"])],
            [Paragraph(f"<b>Domicilio:</b> {html.escape(str(cotizacion.get('domicilio') or '-'))}", estilos["Normal"]), ""],
        ]
        tabla_cliente = Table(datos_cliente, colWidths=[85 * mm, 85 * mm])
        tabla_cliente.setStyle(TableStyle([("SPAN", (0, 0), (1, 0)), ("SPAN", (0, 3), (1, 3)), ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#d4d4d8")), ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor("#f97316")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f4f4f5")), ("PADDING", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        contenido.extend([tabla_cliente, Spacer(1, 7 * mm)])

        if tipo == "empresa":
            # --- PDF INTERNO: tabla con precio_base, taxas, costo, precio_venta y totales integrados ---
            col_w = [68 * mm, 16 * mm, 22 * mm, 22 * mm, 22 * mm, 22 * mm]
            filas_emp = [[
                Paragraph("<b>MATERIAL</b>", estilos["TextoBlanco"]),
                Paragraph("<b>CANT.</b>", estilos["TextoBlancoCentro"]),
                Paragraph("<b>PRECIO BASE</b>", estilos["TextoBlancoDerecha"]),
                Paragraph("<b>TAXAS (8.25%)</b>", estilos["TextoBlancoDerecha"]),
                Paragraph("<b>COSTO</b>", estilos["TextoBlancoDerecha"]),
                Paragraph("<b>PRECIO VENTA</b>", estilos["TextoBlancoDerecha"]),
            ]]
            total_costo_acum = 0.0
            total_base_acum = 0.0
            total_taxas_acum = 0.0
            for item in productos:
                precio_base_unit = float(item.get("precio_base") or 0)
                cant = int(item.get("cantidad") or 0)
                precio_venta = float(item.get("precio_final") or 0)
                total_base = round(precio_base_unit * cant, 2)
                sin_taxas = es_producto_sin_taxas(item.get("nombre"))
                taxas = 0.0 if sin_taxas else round(total_base * 0.0825, 2)
                costo = round(total_base + taxas, 2)
                total_base_acum += total_base
                total_taxas_acum += taxas
                total_costo_acum += costo
                filas_emp.append([
                    Paragraph(html.escape(str(item.get("nombre") or "Articulo")), estilos["Normal"]),
                    Paragraph(str(cant), estilos["Centro"]),
                    Paragraph(moneda_pdf(total_base), estilos["Derecha"]),
                    Paragraph(
                        f"{moneda_pdf(taxas)}<br/><font size='6'>Sin taxas</font>"
                        if sin_taxas else moneda_pdf(taxas),
                        estilos["Derecha"],
                    ),
                    Paragraph(moneda_pdf(costo), estilos["Derecha"]),
                    Paragraph(moneda_pdf(precio_venta), estilos["Derecha"]),
                ])

            num_prods = len(productos)
            estilos_tabla = [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#27272a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, num_prods), 0.4, colors.HexColor("#e4e4e7")),
                ("PADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, num_prods), [colors.white, colors.HexColor("#fafafa")]),
            ]

            # Fila de sumas de cada columna (precio base, taxas, costo, precio venta)
            filas_emp.append([
                Paragraph("<b>SUBTOTALES:</b>", estilos["TextoBlancoDerecha"]),
                "",
                Paragraph(f"<b>{moneda_pdf(total_base_acum)}</b>", estilos["TextoBlancoDerecha"]),
                Paragraph(f"<b>{moneda_pdf(total_taxas_acum)}</b>", estilos["TextoBlancoDerecha"]),
                Paragraph(f"<b>{moneda_pdf(total_costo_acum)}</b>", estilos["TextoBlancoDerecha"]),
                Paragraph(f"<b>{moneda_pdf(subtotal)}</b>", estilos["TextoBlancoDerecha"]),
            ])

            if descuento > 0:
                filas_emp.append([
                    Paragraph("<b>DESCUENTO:</b>", estilos["TextoBlancoDerecha"]),
                    "",
                    "",
                    "",
                    "",
                    Paragraph(f"<b>-{moneda_pdf(descuento)}</b>", estilos["TextoBlancoDerecha"]),
                ])
                filas_emp.append([
                    Paragraph("<b>TOTAL:</b>", estilos["TextoBlancoDerecha"]),
                    "",
                    "",
                    "",
                    "",
                    Paragraph(f"<b>{moneda_pdf(total)}</b>", estilos["TextoBlancoDerecha"]),
                ])
                estilos_tabla.extend([
                    ("SPAN", (0, -3), (1, -3)),
                    ("BACKGROUND", (0, -3), (-1, -3), colors.HexColor("#3f3f46")),
                    ("LINEABOVE", (0, -3), (-1, -3), 1.5, colors.HexColor("#27272a")),
                    ("SPAN", (0, -2), (4, -2)),
                    ("BACKGROUND", (0, -2), (-1, -2), colors.HexColor("#52525b")),
                    ("SPAN", (0, -1), (4, -1)),
                    ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#27272a")),
                    ("LINEBELOW", (0, -1), (-1, -1), 2, colors.HexColor("#f97316")),
                ])
            else:
                filas_emp.append([
                    Paragraph("<b>TOTAL:</b>", estilos["TextoBlancoDerecha"]),
                    "",
                    "",
                    "",
                    "",
                    Paragraph(f"<b>{moneda_pdf(total)}</b>", estilos["TextoBlancoDerecha"]),
                ])
                estilos_tabla.extend([
                    ("SPAN", (0, -2), (1, -2)),
                    ("BACKGROUND", (0, -2), (-1, -2), colors.HexColor("#3f3f46")),
                    ("LINEABOVE", (0, -2), (-1, -2), 1.5, colors.HexColor("#27272a")),
                    ("SPAN", (0, -1), (4, -1)),
                    ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#27272a")),
                    ("LINEBELOW", (0, -1), (-1, -1), 2, colors.HexColor("#f97316")),
                ])

            tabla_emp = Table(filas_emp, colWidths=col_w)
            tabla_emp.setStyle(TableStyle(estilos_tabla))
            contenido.append(tabla_emp)
        else:
            # --- PDF CLIENTE: lista de articulos con cantidad y precio cobrado ---
            col_w_cli = [105 * mm, 20 * mm, 45 * mm]
            filas = [[
                Paragraph("<b>ARTICULOS INCLUIDOS</b>", estilos["TextoBlanco"]),
                Paragraph("<b>CANT.</b>", estilos["TextoBlancoCentro"]),
                Paragraph("<b>PRECIO</b>", estilos["TextoBlancoDerecha"]),
            ]]
            for item in productos:
                sin_taxas = es_producto_sin_taxas(item.get("nombre"))
                nombre = html.escape(str(item.get("nombre") or "Articulo"))
                if sin_taxas:
                    nombre += "<br/><font size='7' color='#15803d'>Sin taxas</font>"
                filas.append([
                    Paragraph(nombre, estilos["Normal"]),
                    Paragraph(str(int(item.get("cantidad") or 0)), estilos["Centro"]),
                    Paragraph(moneda_pdf(item.get("precio_final")), estilos["Derecha"]),
                ])
            tabla_productos = Table(filas, colWidths=col_w_cli)
            tabla_productos.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#27272a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#e4e4e7")),
                ("PADDING", (0, 0), (-1, -1), 8),
                ("ALIGN", (1, 0), (1, -1), "CENTER"),
                ("ALIGN", (2, 0), (2, -1), "RIGHT"),
            ]))
            contenido.extend([tabla_productos, Spacer(1, 7 * mm)])

            filas_resumen = []
            if descuento > 0:
                filas_resumen.extend([
                    ["Subtotal", moneda_pdf(subtotal)],
                    ["Descuento", f"-{moneda_pdf(descuento)}"],
                ])
            filas_resumen.append([
                Paragraph("<b>TOTAL</b>", estilos["TextoBlanco"]),
                Paragraph(f"<b>{moneda_pdf(total)}</b>", estilos["TextoBlancoDerecha"]),
            ])
            resumen = Table(filas_resumen, colWidths=[45 * mm, 40 * mm], hAlign="RIGHT")
            resumen.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#27272a")), ("TEXTCOLOR", (0, 0), (-1, -1), colors.white), ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("LINEABOVE", (0, -1), (-1, -1), 0.7, colors.HexColor("#71717a")), ("PADDING", (0, 0), (-1, -1), 7)]))
            contenido.append(resumen)
            contenido.append(Spacer(1, 6 * mm))

            estilo_terminos_cot = ParagraphStyle(
                "TerminosCot",
                fontName="Helvetica",
                fontSize=7.5,
                leading=10,
                textColor=colors.HexColor("#431407"),
            )
            estilo_terminos_cot_tit = ParagraphStyle(
                "TerminosCotTit",
                fontName="Helvetica-Bold",
                fontSize=8.5,
                leading=11,
                textColor=colors.HexColor("#c2410c"),
            )
            terminos_cot_items = [
                Paragraph("<b>RESUMEN DE TÉRMINOS Y CONDICIONES DEL SERVICIO</b>", estilo_terminos_cot_tit),
                Paragraph("• Al utilizar nuestros servicios usted acepta los términos y condiciones de TS Network.", estilo_terminos_cot),
                Paragraph("• El equipo de cámaras pasa a ser del cliente una vez que termina de pagar el trabajo en su totalidad.", estilo_terminos_cot),
                Paragraph("• El cliente no puede alterar o cambiar los accesos al equipo ni resetear hasta que no quede saldado el total de la deuda.", estilo_terminos_cot),
                Paragraph("• Los términos y condiciones pueden cambiar y es obligación del cliente revisar periódicamente la página para informarse sobre estos cambios.", estilo_terminos_cot),
            ]
            tabla_terminos_cot = Table([[terminos_cot_items]], colWidths=[170 * mm])
            tabla_terminos_cot.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fff7ed")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#fdba74")),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]))
            contenido.append(tabla_terminos_cot)
        documento.build(contenido)

        mysql.connection.commit()
        pdf_buffer.seek(0)
        return send_file(
            pdf_buffer,
            mimetype="application/pdf",
            as_attachment=False,
            download_name=nombre_archivo,
        )
    except Exception as error:
        mysql.connection.rollback()
        return jsonify({"error": str(error)}), 500
    finally:
        cursor.close()


@app.put("/api/cotizaciones/<int:id_hoja>")
@jwt_required()
def actualizar_cotizacion(id_hoja):
    data = request.get_json(silent=True) or {}
    productos = data.get("productos", {})
    descuento = max(float(data.get("descuento", 0) or 0), 0)
    creado_por = usuario_id_cotizacion()

    if not isinstance(productos, dict):
        return jsonify({"error": "El formato de productos no es válido"}), 400

    productos_insert = []
    for producto, info in productos.items():
        if not isinstance(info, dict):
            continue
        cantidad = int(info.get("cantidad", 0) or 0)
        if cantidad <= 0:
            continue
        productos_insert.append((
            id_hoja,
            int(producto),
            cantidad,
            float(info.get("precioFinal", 0) or 0),
        ))

    if not productos_insert:
        return jsonify({"error": "La cotización debe tener al menos un producto"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT citas.estado
            FROM hojas
            JOIN citas ON citas.id = hojas.cita
            WHERE hojas.id = %s
            FOR UPDATE
            """,
            (id_hoja,),
        )
        hoja = cursor.fetchone()
        if not hoja:
            return jsonify({"error": "Cotización no encontrada"}), 404
        if int(hoja["estado"]) == 9:
            return jsonify({"error": "No se puede modificar una cotización confirmada"}), 409

        cursor.execute(
            "SELECT COUNT(*) AS cantidad FROM cotizaciones_versiones WHERE hoja_id = %s",
            (id_hoja,),
        )
        if int(cursor.fetchone()["cantidad"] or 0) == 0:
            guardar_version_cotizacion(cursor, id_hoja, creado_por, "Estado inicial")

        cursor.execute("DELETE FROM hojas_productos WHERE hoja = %s", (id_hoja,))
        cursor.executemany(
            """
            INSERT INTO hojas_productos (hoja, producto, cantidad, precio_final)
            VALUES (%s, %s, %s, %s)
            """,
            productos_insert,
        )
        cursor.execute("UPDATE hojas SET descuento = %s WHERE id = %s", (descuento, id_hoja))
        version = guardar_version_cotizacion(cursor, id_hoja, creado_por, "Actualización")
        mysql.connection.commit()
        return jsonify({
            "msg": "Cotización actualizada correctamente",
            "productos_guardados": len(productos_insert),
            "version": version,
            "descuento": descuento,
        }), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/cotizaciones/<int:id_hoja>/confirmar-instalacion-legacy")
def confirmar_instalacion(id_hoja):
    cursor = mysql.connection.cursor()

    try:
        cursor.execute(
            """
            SELECT id, tipo, cita
            FROM hojas
            WHERE id = %s
            FOR UPDATE
            """,
            (id_hoja,)
        )
        hoja = cursor.fetchone()

        if not hoja:
            mysql.connection.rollback()
            return jsonify({"error": "Cotizacion no encontrada"}), 404

        if hoja.get("tipo") == "instalacion_confirmada":
            mysql.connection.rollback()
            return jsonify({"error": "Esta instalacion ya fue confirmada"}), 409

        cursor.execute(
            """
            SELECT
                hp.producto,
                hp.cantidad,
                p.descrip,
                p.stock
            FROM hojas_productos hp
            JOIN productos p ON p.id = hp.producto
            WHERE hp.hoja = %s
            FOR UPDATE
            """,
            (id_hoja,)
        )
        productos = cursor.fetchall()

        if not productos:
            mysql.connection.rollback()
            return jsonify({"error": "La cotizacion no tiene productos"}), 400

        sin_stock = [
            {
                "id": producto["producto"],
                "descrip": producto["descrip"],
                "stock": int(producto["stock"] or 0),
                "cantidad": int(producto["cantidad"] or 0),
            }
            for producto in productos
            if int(producto["stock"] or 0) < int(producto["cantidad"] or 0)
        ]

        if sin_stock:
            mysql.connection.rollback()
            return jsonify({
                "error": "Stock insuficiente para confirmar la instalacion",
                "productos": sin_stock,
            }), 409

        productos_actualizados = []
        for producto in productos:
            cantidad = int(producto["cantidad"] or 0)
            producto_id = int(producto["producto"])

            cursor.execute(
                """
                UPDATE productos
                SET stock = stock - %s
                WHERE id = %s
                """,
                (cantidad, producto_id)
            )

            productos_actualizados.append({
                "id": producto_id,
                "descrip": producto["descrip"],
                "cantidad_descontada": cantidad,
                "stock_anterior": int(producto["stock"] or 0),
                "stock_actual": int(producto["stock"] or 0) - cantidad,
            })

        cursor.execute(
            """
            UPDATE hojas
            SET tipo = 'instalacion_confirmada'
            WHERE id = %s
            """,
            (id_hoja,)
        )

        cursor.execute(
            """
            UPDATE citas
            SET estado = 9
            WHERE id = %s
            """,
            (hoja["cita"],)
        )

        mysql.connection.commit()

        return jsonify({
            "msg": "Instalacion confirmada y stock actualizado",
            "productos": productos_actualizados,
        }), 200

    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        cursor.close()

@app.post("/api/cotizaciones/<int:id_hoja>/firma-instalacion-legacy")
def guardar_firma_instalacion(id_hoja):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id, cita, tipo FROM hojas WHERE id = %s", (id_hoja,))
        hoja = cursor.fetchone()
        if not hoja:
            return jsonify({"error": "Cotizacion no encontrada"}), 404
        if hoja.get("tipo") != "instalacion_confirmada":
            return jsonify({"error": "La instalacion no esta confirmada aun"}), 400

        id_cita = hoja["cita"]
        archivo_firma = request.files.get("firma")
        
        firma_path = None
        if archivo_firma:
            from werkzeug.utils import secure_filename
            import os
            import time
            nombre_seguro = secure_filename(archivo_firma.filename)
            timestamp = int(time.time())
            nombre_final = f"firma_inst_{timestamp}_{nombre_seguro}"
            carpeta = os.path.join(app.root_path, "uploads", f"cita_{id_cita}")
            os.makedirs(carpeta, exist_ok=True)
            archivo_firma.save(os.path.join(carpeta, nombre_final))
            firma_path = f"/uploads/cita_{id_cita}/{nombre_final}"
            
            cursor.execute("UPDATE hojas SET firma_instalacion = %s WHERE id = %s", (firma_path, id_hoja))
            mysql.connection.commit()
            
        return jsonify({"msg": "Firma guardada correctamente", "firma_instalacion": firma_path}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/cotizacion/<int:idCotizacion>")
def get_cotizacion_detallada(idCotizacion):
    cursor = mysql.connection.cursor()

    try:
        cursor.execute(
            """
            SELECT
                h.id,
                h.cita,
                h.firma_instalacion,
                h.firma_foto_instalacion,
                h.notas,
            COALESCE(h.descuento, 0) AS descuento,
            c.tipo AS cita_tipo,
                DATE_FORMAT(c.dia, '%%Y-%%m-%%d') AS cita_fecha,
                c.telefono,
                c.domicilio,
                clientes.nombre AS cliente_nombre,
            clientes.email AS cliente_email
            FROM hojas h
            JOIN citas c ON h.cita = c.id
            JOIN clientes ON clientes.id = c.cliente
            WHERE h.id = %s
            """,
            (idCotizacion,)
        )
        hoja_info = cursor.fetchone()

        if not hoja_info:
            return jsonify({"error": "Cotizacion no encontrada"}), 404

        cursor.execute(
            """
            SELECT
                hp.producto,
                p.descrip,
                p.precio AS precio_base,
                hp.cantidad,
                hp.precio_final,
                hp.detalle
            FROM hojas_productos hp
            JOIN productos p ON hp.producto = p.id
            WHERE hp.hoja = %s
            """,
            (idCotizacion,)
        )
        query_productos = cursor.fetchall()
        aplicar_precio_base_servicios(query_productos)

        productos = [
            {
                "id": hoja["producto"],
                "cantidad": float(hoja["cantidad"]),
                "precioFinal": float(hoja["precio_final"] or 0),
                "descrip": hoja["descrip"],
                "detalle": hoja.get("detalle") or "",
            }
            for hoja in query_productos
        ]

        total = round(sum(item["precioFinal"] for item in productos), 2)

        cursor.execute(
            """
            SELECT id
            FROM hojas_inspeccion
            WHERE cita = %s
            """,
            (hoja_info["cita"],)
        )
        inspeccion = cursor.fetchone()

        inspeccion_items = []

        if inspeccion:
            cursor.execute(
                """
                SELECT
                    hi.producto_id,
                    p.descrip AS producto_descrip,
                    p.stock AS producto_stock,
                    p.precio AS producto_precio,
                    hi.cantidad,
                    hi.detalle
                FROM hojas_inspeccion_items hi
                JOIN productos p ON p.id = hi.producto_id
                WHERE hi.inspeccion_id = %s
                """,
                (inspeccion["id"],)
            )
            inspeccion_items = cursor.fetchall()

        return jsonify({
            "productos": productos,
            "total": float(total),
            "firma_instalacion": hoja_info.get("firma_instalacion"),
            "firma_foto_instalacion": hoja_info.get("firma_foto_instalacion"),
            "notas": hoja_info.get("notas"),
            "descuento": float(hoja_info.get("descuento") or 0),
            "inspeccion_items": inspeccion_items,
            "cita_tipo": hoja_info.get("cita_tipo"),
            "cliente": {
                "nombre": hoja_info.get("cliente_nombre") or "",
                "telefono": hoja_info.get("telefono") or "",
                "direccion": hoja_info.get("domicilio") or "",
            },
            "cita_fecha": hoja_info.get("cita_fecha"),
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/cotizaciones/<int:id_hoja>/confirmar-instalacion")
def confirmar_instalacion_sin_stock(id_hoja):
    cursor = mysql.connection.cursor()

    try:
        cursor.execute(
            """
            SELECT id, tipo, cita
            FROM hojas
            WHERE id = %s
            FOR UPDATE
            """,
            (id_hoja,)
        )
        hoja = cursor.fetchone()

        if not hoja:
            mysql.connection.rollback()
            return jsonify({"error": "Cotizacion no encontrada"}), 404

        if hoja.get("tipo") == "instalacion_confirmada":
            mysql.connection.rollback()
            return jsonify({"error": "Esta instalacion ya fue confirmada"}), 409

        cursor.execute(
            """
            UPDATE hojas
            SET tipo = 'instalacion_confirmada'
            WHERE id = %s
            """,
            (id_hoja,)
        )

        cursor.execute(
            """
            UPDATE citas
            SET estado = 9
            WHERE id = %s
            """,
            (hoja["cita"],)
        )

        mysql.connection.commit()

        return jsonify({"msg": "Instalacion confirmada"}), 200

    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        cursor.close()

@app.post("/api/cotizaciones/<int:id_hoja>/firma-instalacion")
def guardar_firma_instalacion_con_materiales(id_hoja):
    items_str = request.form.get("items", "[]")
    notas = request.form.get("notas", "")
    try:
        items = json.loads(items_str)
    except Exception:
        items = []

    archivo_firma = request.files.get("firma")
    archivo_foto = request.files.get("firma_foto")

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT id, cita, tipo, firma_instalacion
            FROM hojas
            WHERE id = %s
            FOR UPDATE
            """,
            (id_hoja,)
        )
        hoja = cursor.fetchone()

        if not hoja:
            mysql.connection.rollback()
            return jsonify({"error": "Cotizacion no encontrada"}), 404

        if hoja.get("tipo") != "instalacion_confirmada":
            mysql.connection.rollback()
            return jsonify({"error": "La instalacion no esta confirmada aun"}), 400

        productos_insert = []
        producto_ids = []

        for item in items:
            producto_id = int(item.get("producto_id") or item.get("id") or 0)
            cantidad = int(float(item.get("cantidad", 0) or 0))

            if producto_id <= 0 or cantidad <= 0:
                continue

            producto_ids.append(producto_id)
            productos_insert.append({
                "producto_id": producto_id,
                "cantidad": cantidad,
                "precio_final": float(item.get("precioFinal", item.get("precio_final", 0)) or 0),
                "detalle": (item.get("detalle") or "")[:255],
            })

        if archivo_firma and not productos_insert:
            mysql.connection.rollback()
            return jsonify({"error": "La hoja de instalacion debe tener materiales para firmar"}), 400

        if archivo_firma:
            if archivo_foto and not allowed_image_file(archivo_foto):
                mysql.connection.rollback()
                return jsonify({"error": "La foto del cliente debe ser una imagen PNG o JPG"}), 400

        precios_actuales = {}
        if producto_ids:
            placeholders = ", ".join(["%s"] * len(producto_ids))
            cursor.execute(
                f"""
                SELECT producto, precio_final
                FROM hojas_productos
                WHERE hoja = %s AND producto IN ({placeholders})
                """,
                tuple([id_hoja] + producto_ids)
            )
            precios_actuales = {
                int(row["producto"]): float(row["precio_final"] or 0)
                for row in cursor.fetchall()
            }

        cursor.execute("DELETE FROM hojas_productos WHERE hoja = %s", (id_hoja,))

        if productos_insert:
            rows = []
            for item in productos_insert:
                precio_final = item["precio_final"]
                if precio_final <= 0:
                    precio_final = precios_actuales.get(item["producto_id"], 0)

                rows.append((
                    id_hoja,
                    item["producto_id"],
                    item["cantidad"],
                    precio_final,
                    item["detalle"],
                ))

            cursor.executemany(
                """
                INSERT INTO hojas_productos (hoja, producto, cantidad, precio_final, detalle)
                VALUES (%s, %s, %s, %s, %s)
                """,
                rows
            )

        # Update notes
        cursor.execute("UPDATE hojas SET notas = %s WHERE id = %s", (notas or None, id_hoja))

        firma_path = None
        foto_path = None
        productos_actualizados = []

        if archivo_firma:
            # Solo descontar del stock y guardar firma si NO tiene firma guardada
            if not hoja.get("firma_instalacion"):
                id_cita = hoja["cita"]
                carpeta = os.path.join(UPLOADS_DIR, f"cita_{id_cita}")
                os.makedirs(carpeta, exist_ok=True)

                cursor.execute(
                    """
                    SELECT
                        hp.producto,
                        hp.cantidad,
                        p.descrip,
                        p.stock
                    FROM hojas_productos hp
                    JOIN productos p ON p.id = hp.producto
                    WHERE hp.hoja = %s
                    FOR UPDATE
                    """,
                    (id_hoja,)
                )
                productos = cursor.fetchall()

                sin_stock = [
                    {
                        "id": producto["producto"],
                        "descrip": producto["descrip"],
                        "stock": int(producto["stock"] or 0),
                        "cantidad": int(producto["cantidad"] or 0),
                    }
                    for producto in productos
                    if int(producto["stock"] or 0) < int(producto["cantidad"] or 0)
                ]

                if sin_stock:
                    mysql.connection.rollback()
                    return jsonify({
                        "error": "Stock insuficiente para firmar la instalacion",
                        "productos": sin_stock,
                    }), 409

                for producto in productos:
                    cantidad = int(producto["cantidad"] or 0)
                    producto_id = int(producto["producto"])
                    stock_anterior = int(producto["stock"] or 0)

                    cursor.execute(
                        """
                        UPDATE productos
                        SET stock = stock - %s
                        WHERE id = %s
                        """,
                        (cantidad, producto_id)
                    )

                    productos_actualizados.append({
                        "id": producto_id,
                        "descrip": producto["descrip"],
                        "cantidad_descontada": cantidad,
                        "stock_anterior": stock_anterior,
                        "stock_actual": stock_anterior - cantidad,
                    })

                nombre_seguro_firma = secure_filename(archivo_firma.filename)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                nombre_final_firma = f"firma_inst_{timestamp}_{nombre_seguro_firma}"
                archivo_firma.save(os.path.join(carpeta, nombre_final_firma))
                firma_path = f"/uploads/cita_{id_cita}/{nombre_final_firma}"

                if archivo_foto:
                    nombre_seguro_foto = secure_filename(archivo_foto.filename)
                    nombre_final_foto = f"foto_firma_inst_{timestamp}_{nombre_seguro_foto}"
                    archivo_foto.save(os.path.join(carpeta, nombre_final_foto))
                    foto_path = f"/uploads/cita_{id_cita}/{nombre_final_foto}"
                    cursor.execute(
                        "UPDATE hojas SET firma_instalacion = %s, firma_foto_instalacion = %s WHERE id = %s",
                        (firma_path, foto_path, id_hoja)
                    )
                else:
                    cursor.execute(
                        "UPDATE hojas SET firma_instalacion = %s WHERE id = %s",
                        (firma_path, id_hoja)
                    )

                optin_name = request.form.get("optin_name")
                optin_phone = request.form.get("optin_phone")
                optin_service = request.form.get("optin_service") in ("1", "true", "True", True, 1)
                optin_promo = request.form.get("optin_promo") in ("1", "true", "True", True, 1)
                if optin_name and optin_phone:
                    cursor.execute("SELECT cliente FROM citas WHERE id = %s", (id_cita,))
                    c_row = cursor.fetchone() or {}
                    cliente_id = c_row.get("cliente")
                    procesar_sms_optin(
                        mysql.connection,
                        cliente_id,
                        id_cita,
                        id_hoja,
                        "instalacion",
                        optin_name,
                        optin_phone,
                        optin_service,
                        optin_promo,
                        request,
                    )

        mysql.connection.commit()

        return jsonify({
            "msg": "Hoja de instalacion guardada correctamente",
            "firma_instalacion": firma_path,
            "firma_foto_instalacion": foto_path,
            "productos": productos_actualizados,
        }), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/agenda/editar-cita")
def agenda_editar_cita():
    data = request.get_json(silent=True) or {}
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE clientes SET nombre = %s WHERE id = %s", (data.get("nombre").strip().upper(), data.get("idcliente")))
    cursor.execute("UPDATE citas SET dia = %s, hora = %s, notas = %s, telefono = %s, domicilio = %s WHERE id = %s", (data.get("dia"), data.get("hora"), data.get("notas").strip(), re.sub(r'\D', '', data.get("telefono")), data.get("direccion").strip().upper(), data.get("idcita")))
    mysql.connection.commit()
    cursor.close()
    return jsonify(), 200

@app.post("/api/cotizacion/nueva")
@jwt_required()
def crear_cotizacion():
    data = request.get_json(silent=True) or {}
    id_cita = data.get("cita")
    productos = data.get("productos", {})
    descuento = max(float(data.get("descuento", 0) or 0), 0)
    creado_por = usuario_id_cotizacion()

    if not id_cita or not isinstance(productos, dict):
        return jsonify({"error": "Datos de cotización incompletos"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "INSERT INTO hojas (cita, tipo, descuento) VALUES (%s, 'instalacion', %s)",
            (id_cita, descuento),
        )
        id_hoja = cursor.lastrowid
        productos_insert = []
        for producto, info in productos.items():
            if not isinstance(info, dict):
                continue
            cantidad = int(info.get("cantidad", 0) or 0)
            if cantidad <= 0:
                continue
            productos_insert.append((id_hoja, int(producto), cantidad, float(info.get("precioFinal", 0) or 0)))
        if not productos_insert:
            return jsonify({"error": "La cotización debe tener al menos un producto"}), 400

        cursor.executemany(
            "INSERT INTO hojas_productos (hoja, producto, cantidad, precio_final) VALUES (%s, %s, %s, %s)",
            productos_insert,
        )
        version = guardar_version_cotizacion(cursor, id_hoja, creado_por, "Cotización creada")
        mysql.connection.commit()
        return jsonify({"msg": "Cotización creada", "id": id_hoja, "version": version}), 201
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/fetch-detalles/<int:idcita>")
def fetch_detalles(idcita):
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT tipo FROM citas WHERE id = %s", (idcita,))
    tipo = cursor.fetchone()["tipo"]
    if not tipo:
        return jsonify({"error": "Cita no encontrada"}), 404
    cursor.execute("SELECT pregunta, respuesta FROM citas_preguntas WHERE cita = %s", (idcita,))
    detalles = cursor.fetchall()
    cursor.close()
    return jsonify({"tipo": tipo, "detalles": detalles}), 200

@app.put("/api/actualizar-detalles/<int:idcita>")
def actualizar_detalles(idcita):
    data = request.get_json()
    respuestas = data.get("respuestas", {})

    if not respuestas:
        return jsonify({"error": "No se enviaron respuestas"}), 400

    cursor = mysql.connection.cursor()

    try:
        for pregunta, respuesta in respuestas.items():
            cursor.execute("""
                SELECT id 
                FROM citas_preguntas 
                WHERE cita = %s AND pregunta = %s
            """, (idcita, pregunta))

            existe = cursor.fetchone()

            if existe:
                cursor.execute("""
                    UPDATE citas_preguntas
                    SET respuesta = %s
                    WHERE cita = %s AND pregunta = %s
                """, (respuesta, idcita, pregunta))
            else:
                cursor.execute("""
                    INSERT INTO citas_preguntas (cita, pregunta, respuesta)
                    VALUES (%s, %s, %s)
                """, (idcita, pregunta, respuesta))

        mysql.connection.commit()

        return jsonify({"msg": "Detalles actualizados correctamente"}), 200

    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        cursor.close()

@app.post("/api/editar_modelo_nvr")
def editar_modelo_nvr():
    data = request.get_json()

    idcita = data.get("idcita")
    nuevo_modelo = data.get("nuevoModelo", "").strip()

    if not idcita:
        return jsonify({"error": "Falta idcita"}), 400

    cursor = mysql.connection.cursor()

    try:
        cursor.execute("""
            SELECT id
            FROM citas_preguntas
            WHERE cita = %s AND pregunta = 'modelonvr'
        """, (idcita,))

        existe = cursor.fetchone()

        if existe:
            cursor.execute("""
                UPDATE citas_preguntas
                SET respuesta = %s
                WHERE cita = %s AND pregunta = 'modelonvr'
            """, (nuevo_modelo, idcita))
        else:
            cursor.execute("""
                INSERT INTO citas_preguntas (cita, pregunta, respuesta)
                VALUES (%s, 'modelonvr', %s)
            """, (idcita, nuevo_modelo))

        mysql.connection.commit()

        return jsonify({
            "msg": "Modelo de NVR actualizado correctamente",
            "idcita": idcita,
            "modelo": nuevo_modelo
        }), 200

    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        cursor.close()

@app.get("/api/clientes/<int:id_cliente>")
def obtener_datos_cliente(id_cliente):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id AS idcliente, nombre, email FROM clientes WHERE id = %s",(id_cliente,))
        cliente = cursor.fetchone()
        if not cliente:
            return jsonify({"error": "Cliente no encontrado"}), 404

        cursor.execute("""
            SELECT
                citas.id AS idcita,
                DATE_FORMAT(citas.dia, '%%e %%M %%Y') AS dia,
                DATE_FORMAT(citas.hora, '%%h:%%i %%p') AS hora,
                tipo,
                notas,
                telefono,
                domicilio,
                auth.fullname AS asignado,
                citas_estados.estado AS estado,
                citas_estados.color AS color,
                DATE_FORMAT(citas.dia, '%%Y-%%m-%%d') AS dia_format,
                DATE_FORMAT(citas.hora, '%%h:%%i %%p') AS hora_format,
                DATE_FORMAT(citas.hora, '%%H:%%i') AS hora_24,
                citas.estado AS idestado,
                citas.asignado AS idasignado,
                COALESCE(citas.eliminado, 0) AS eliminado,
                COALESCE(deuda_cita.total, 0) AS deuda_cita,
                COALESCE(pagado_cita.total, 0) AS pagado_cita
            FROM citas
            JOIN auth ON auth.id = citas.asignado
            JOIN citas_estados ON citas_estados.id = citas.estado
            LEFT JOIN (
                SELECT p.cita, SUM(pc.monto) AS total
                FROM pagos p
                JOIN pagos_cuotas pc ON pc.pago = p.id
                WHERE pc.pagado = 0
                GROUP BY p.cita
            ) deuda_cita ON deuda_cita.cita = citas.id
            LEFT JOIN (
                SELECT
                    p.cita,
                    SUM(COALESCE(p.enganche, 0))
                    + SUM(COALESCE(cuotas_pagadas.total, 0)) AS total
                FROM pagos p
                LEFT JOIN (
                    SELECT pago, SUM(monto) AS total
                    FROM pagos_cuotas
                    WHERE pagado = 1
                    GROUP BY pago
                ) cuotas_pagadas ON cuotas_pagadas.pago = p.id
                GROUP BY p.cita
            ) pagado_cita ON pagado_cita.cita = citas.id
            WHERE citas.cliente = %s
            ORDER BY citas.dia DESC, hora DESC
        """, (id_cliente,))
        citas = cursor.fetchall()
        cursor.execute("SELECT id, fullname FROM auth WHERE habilitado = 1 ORDER BY fullname;")
        users = cursor.fetchall()
        cursor.execute("SELECT id, estado, color FROM citas_estados ORDER BY estado;")
        estados = cursor.fetchall()
        cursor.execute("""
            SELECT COALESCE(SUM(pc.monto), 0) AS deuda_total
            FROM pagos p
            JOIN pagos_cuotas pc ON pc.pago = p.id
            WHERE p.cliente = %s
              AND pc.pagado = 0;
        """, (id_cliente,))
        deuda_total = cursor.fetchone()
        deuda_total = float(deuda_total["deuda_total"]) if deuda_total else 0.0
        return jsonify({"cliente": cliente, "citas": citas, "users": users, "estados": estados, "deuda_total": deuda_total}), 200
    except Exception as e:
        print("Error interno:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.put("/api/clientes/<int:id_cliente>/nombre")
@jwt_required()
def actualizar_nombre_cliente(id_cliente):
    data = request.get_json(silent=True) or {}
    nombre = (data.get("nombre") or "").strip().upper()

    if not nombre:
        return jsonify({"error": "Nombre requerido"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id FROM clientes WHERE id = %s", (id_cliente,))
        if not cursor.fetchone():
            return jsonify({"error": "Cliente no encontrado"}), 404

        cursor.execute(
            "UPDATE clientes SET nombre = %s WHERE id = %s",
            (nombre, id_cliente),
        )
        mysql.connection.commit()
        return jsonify({"nombre": nombre}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.put("/api/clientes/<int:id_cliente>/email")
def actualizar_email_cliente(id_cliente):
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()

    if not email:
        return jsonify({"error": "Email requerido"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "UPDATE clientes SET email = %s WHERE id = %s",
            (email, id_cliente),
        )
        actualizado = cursor.rowcount
        mysql.connection.commit()

        if actualizado == 0:
            return jsonify({"error": "Cliente no encontrado"}), 404

        return jsonify({"email": email}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/clientes/<int:id_cliente>/desinstalacion-falta-pago")
def desinstalacion_falta_pago_cliente(id_cliente):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id, nombre FROM clientes WHERE id = %s", (id_cliente,))
        cliente = cursor.fetchone()
        if not cliente:
            return jsonify({"error": "Cliente no encontrado"}), 404

        # 1. Actualizar estado de las citas activas/no eliminadas del cliente a DESINTALACIÓN A PROGRAMAR (id 10)
        cursor.execute("SELECT id FROM citas_estados WHERE estado LIKE %s OR id = 10 ORDER BY (id = 10) DESC LIMIT 1", ("%DESINTALACI%A PROGRAMAR%",))
        estado_desinst = cursor.fetchone()
        id_estado_desinst = estado_desinst["id"] if estado_desinst else 10

        cursor.execute("""
            UPDATE citas
            SET estado = %s,
                notas = CASE
                    WHEN notas IS NULL OR notas = '' THEN CONCAT('[DESINSTALACIÓN POR FALTA DE PAGO - ', CURDATE(), ']')
                    WHEN notas LIKE '%%[DESINSTALACIÓN POR FALTA DE PAGO%%' THEN notas
                    ELSE CONCAT(notas, '\n[DESINSTALACIÓN POR FALTA DE PAGO - ', CURDATE(), ']')
                END
            WHERE cliente = %s AND COALESCE(eliminado, 0) = 0
        """, (id_estado_desinst, id_cliente))
        citas_actualizadas = cursor.rowcount

        # 2. Pausar cobros recurrentes activos del cliente
        recurrentes_pausados = 0
        try:
            cursor.execute("UPDATE cobros_recurrentes SET activa = 0 WHERE cliente_id = %s AND activa = 1", (id_cliente,))
            recurrentes_pausados = cursor.rowcount
        except Exception as err:
            print("Aviso al pausar cobros recurrentes:", err)

        # 3. Cancelar todas las cuotas pendientes (pagado = 0) del cliente poniéndolas en pagado = 2 (cancelada)
        cursor.execute("""
            UPDATE pagos_cuotas
            SET pagado = 2,
                nota = CASE
                    WHEN nota IS NULL OR nota = '' THEN 'CANCELADA POR FALTA DE PAGO'
                    WHEN nota LIKE '%%CANCELADA POR FALTA DE PAGO%%' THEN nota
                    ELSE CONCAT(nota, ' | CANCELADA POR FALTA DE PAGO')
                END
            WHERE pagado = 0
              AND pago IN (SELECT id FROM pagos WHERE cliente = %s)
        """, (id_cliente,))
        cuotas_canceladas = cursor.rowcount

        mysql.connection.commit()
        return jsonify({
            "msg": "Desinstalación por falta de pago registrada con éxito",
            "cliente_id": id_cliente,
            "citas_actualizadas": citas_actualizadas,
            "recurrentes_pausados": recurrentes_pausados,
            "cuotas_canceladas": cuotas_canceladas,
        }), 200
    except Exception as e:
        mysql.connection.rollback()
        print("Error en desinstalacion falta de pago:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.patch("/api/citas/<int:id_cita>/eliminar")
@jwt_required()
def eliminar_cita(id_cita):
    claims = get_jwt()
    identidad = get_jwt_identity()
    usuario_claim = claims.get("user")
    if isinstance(usuario_claim, dict):
        usuario_id = usuario_claim.get("id")
    elif isinstance(identidad, dict):
        usuario_id = identidad.get("id")
    else:
        usuario_id = identidad

    try:
        usuario_id = int(usuario_id)
    except (TypeError, ValueError):
        return jsonify({"error": "Sesion de usuario invalida"}), 401

    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT rol FROM auth WHERE id = %s AND habilitado = 1", (usuario_id,))
        usuario = cursor.fetchone()
        if not usuario or str(usuario.get("rol") or "").strip().lower() != "superadmin":
            return jsonify({"error": "Solo un superadmin puede deshabilitar citas"}), 403

        cursor.execute(
            "UPDATE citas SET eliminado = 1 WHERE id = %s AND COALESCE(eliminado, 0) = 0",
            (id_cita,),
        )
        if cursor.rowcount == 0:
            cursor.execute("SELECT id FROM citas WHERE id = %s", (id_cita,))
            if not cursor.fetchone():
                return jsonify({"error": "Cita no encontrada"}), 404
        mysql.connection.commit()
        return jsonify({"msg": "Cita deshabilitada correctamente"}), 200
    except Exception as error:
        mysql.connection.rollback()
        return jsonify({"error": str(error)}), 500
    finally:
        cursor.close()
@app.put("/api/citas/actualizar/<int:id_cita>")
def actualizar_cita(id_cita):
    data = request.get_json(silent=True) or {}
    telefono = re.sub(r'\D', '', data["telefono"])
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE citas SET dia = %s, hora = %s, notas = %s, telefono = %s, domicilio = %s, asignado = %s, estado = %s WHERE id = %s", (data.get("fecha"), data.get("horario"), data.get("notas").strip(), telefono, data.get("direccion").strip().upper(), data.get("asignado"), data.get("estado"), id_cita))
    mysql.connection.commit()
    cursor.close()
    return jsonify({"msg": "Cita actualizada correctamente"}), 200

@app.get("/api/clientes/buscar/info")
def busqueda_clientes():
    q = request.args.get("q", "").strip()

    if not q:
        return jsonify({"clientes": []}), 200

    cursor = mysql.connection.cursor()
    try:
        palabras = [palabra for palabra in q.split() if palabra]
        telefono = re.sub(r"\D", "", q)
        condiciones = []
        parametros = []

        if palabras:
            condiciones_nombre = " AND ".join(["clientes.nombre LIKE %s"] * len(palabras))
            condiciones_domicilio = " AND ".join(["citas.domicilio LIKE %s"] * len(palabras))
            condiciones.extend([f"({condiciones_nombre})", f"({condiciones_domicilio})"])
            parametros.extend([f"%{palabra}%" for palabra in palabras])
            parametros.extend([f"%{palabra}%" for palabra in palabras])

        if telefono:
            condiciones.append("citas.telefono LIKE %s")
            parametros.append(f"%{telefono}%")

        query = f"""
            SELECT
                clientes.id,
                clientes.nombre,
                clientes.email,
                COALESCE(GROUP_CONCAT(DISTINCT NULLIF(citas.telefono, '') SEPARATOR ' / '), '') AS telefono,
                COALESCE(GROUP_CONCAT(DISTINCT NULLIF(citas.domicilio, '') SEPARATOR ' / '), '') AS domicilio
            FROM clientes
            LEFT JOIN citas ON citas.cliente = clientes.id
            WHERE {' OR '.join(condiciones)}
            GROUP BY clientes.id, clientes.nombre, clientes.email
            ORDER BY clientes.nombre ASC
            LIMIT 20
        """
        cursor.execute(query, tuple(parametros))
        clientes = cursor.fetchall()

        return jsonify({"clientes": clientes}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/clientes/buscar/citas/<int:id_cliente>")
def buscar_citas_cliente(id_cliente):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id, DATE_FORMAT(dia, '%%e %%M %%Y') AS dia, DATE_FORMAT(hora, '%%h:%%i %%p') AS hora, DATE_FORMAT(dia, '%%Y-%%m-%%d') AS dia_original FROM citas WHERE cliente = %s ORDER BY dia DESC, hora DESC", (id_cliente,))
        citas = cursor.fetchall()
        return jsonify({"citas": citas}), 200
    except Exception as e:
        print("Error interno:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/clientes/pagos/<int:id_cita>")
def obtener_pagos_cliente(id_cita):
    cursor = mysql.connection.cursor()
    try:
        # Traer el plan de pagos (registro padre)
        tiene_metodo_enganche = table_has_column("pagos", "enganche_metodo")
        if tiene_metodo_enganche:
            cursor.execute(
                """
                SELECT pagos.id AS id_pago,
                       pagos.total,
                       COALESCE(pagos.enganche, 0) AS enganche,
                       DATE_FORMAT(pagos.fecha, '%%Y-%%m-%%d') AS fecha_enganche,
                       pagos.enganche_metodo AS idmetodo_enganche,
                       pagos_metodos.metodo AS metodo_enganche
                FROM pagos
                LEFT JOIN pagos_metodos ON pagos_metodos.id = pagos.enganche_metodo
                WHERE pagos.cita = %s
                LIMIT 1
                """,
                (id_cita,)
            )
        else:
            cursor.execute(
                "SELECT id AS id_pago, total, COALESCE(enganche, 0) AS enganche, DATE_FORMAT(fecha, '%%Y-%%m-%%d') AS fecha_enganche FROM pagos WHERE cita = %s LIMIT 1",
                (id_cita,)
            )
        plan = cursor.fetchone()

        if not plan:
            return jsonify({"cuotas": [], "id_pago": None, "total": 0}), 200

        id_pago = plan["id_pago"]
        total   = float(plan["total"])
        enganche = float(plan.get("enganche") or 0)

        cursor.execute(
            """
            SELECT pagos_cuotas.id AS idcuota,
                   pagos_cuotas.monto AS monto,
                   pagos_cuotas.interes AS interes,
                   pagos_cuotas.pagado AS pagado,
                   pagos_cuotas.vencimiento AS vencimiento,
                   pagos_cuotas.fechapago AS fechapago,
                   pagos_cuotas.metodo AS idmetodo,
                   pagos_metodos.metodo AS metodo,
                   pagos_cuotas.nota AS nota,
                   pagos_cuotas.comprobante AS comprobante
            FROM pagos_cuotas
            LEFT JOIN pagos_metodos ON pagos_metodos.id = pagos_cuotas.metodo
            WHERE pagos_cuotas.pago = %s
            ORDER BY pagos_cuotas.vencimiento ASC
            """,
            (id_pago,)
        )
        cuotas = cursor.fetchall()
        return jsonify({
            "cuotas": cuotas,
            "id_pago": id_pago,
            "total": total,
            "enganche": enganche,
            "fecha_enganche": plan.get("fecha_enganche"),
            "idmetodo_enganche": plan.get("idmetodo_enganche"),
            "metodo_enganche": plan.get("metodo_enganche") or "",
        }), 200
    except Exception as e:
        print("Error interno:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.put("/api/plan-de-pagos/<int:id_pago>")
def actualizar_plan_de_pagos(id_pago):
    data = request.get_json(silent=True) or {}
    monto_total = data.get("montoTotal")
    enganche    = data.get("enganche", 0)
    id_metodo_enganche = data.get("idMetodoEnganche") or data.get("engancheMetodo")
    cuotas      = data.get("cuotas", [])

    if monto_total is None:
        return jsonify({"error": "Faltan datos obligatorios"}), 400

    monto_total = float(monto_total)
    enganche = float(enganche or 0)
    if not cuotas and abs(enganche - monto_total) >= 0.01:
        return jsonify({"error": "Solo se permiten 0 cuotas cuando el enganche cubre la totalidad del pago"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id, COALESCE(enganche, 0) AS enganche FROM pagos WHERE id = %s LIMIT 1", (id_pago,))
        if not cursor.fetchone():
            return jsonify({"error": "Plan de pagos no encontrado"}), 404

        # 1) Actualizar el total del plan padre. El enganche no se modifica; solo su metodo si existe la columna.
        if table_has_column("pagos", "enganche_metodo"):
            id_metodo_enganche = int(id_metodo_enganche) if id_metodo_enganche else None
            cursor.execute(
                "UPDATE pagos SET total = %s, enganche_metodo = %s WHERE id = %s",
                (float(monto_total), id_metodo_enganche, id_pago)
            )
        else:
            cursor.execute(
                "UPDATE pagos SET total = %s WHERE id = %s",
                (float(monto_total), id_pago)
            )

        # 2) Reemplazar las cuotas: borrar todas y reescribir desde el payload.
        cursor.execute("DELETE FROM pagos_cuotas WHERE pago = %s", (id_pago,))

        for cuota in cuotas:
            monto       = float(cuota.get("monto", 0))
            interes     = float(cuota.get("interes", 0))
            vencimiento = cuota.get("vencimiento")
            val_pagado  = cuota.get("pagado", 0)
            if isinstance(val_pagado, bool):
                pagado = 1 if val_pagado else 0
            else:
                try:
                    pagado = int(val_pagado)
                except (ValueError, TypeError):
                    pagado = 0
            fechapago   = normalizar_fecha_mysql(cuota.get("fechapago")) if pagado == 1 else None
            metodo      = int(cuota.get("idmetodo") or cuota.get("metodo") or 1)
            nota        = (cuota.get("nota") or "").strip()
            comprobante = (cuota.get("comprobante") or "").strip()

            if pagado == 1 and not fechapago:
                cursor.execute(
                    """
                    INSERT INTO pagos_cuotas (pago, monto, interes, vencimiento, pagado, fechapago, metodo, nota, comprobante)
                    VALUES (%s, %s, %s, %s, %s, NOW(), %s, %s, %s)
                    """,
                    (id_pago, monto, interes, vencimiento, pagado, metodo, nota, comprobante)
                )
            else:
                cursor.execute(
                    """
                    INSERT INTO pagos_cuotas (pago, monto, interes, vencimiento, pagado, fechapago, metodo, nota, comprobante)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (id_pago, monto, interes, vencimiento, pagado, fechapago, metodo, nota, comprobante)
                )

        mysql.connection.commit()
        return jsonify({"msg": "Plan de pagos actualizado correctamente"}), 200

    except Exception as e:
        mysql.connection.rollback()
        print("Error al actualizar plan de pagos:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/plan-de-pagos")
def crear_plan_de_pagos():
    data = request.get_json(silent=True) or {}

    id_cliente = data.get("idCliente")
    id_cita    = data.get("idCita")
    monto_total = data.get("montoTotal")
    enganche    = data.get("enganche", 0)
    id_metodo_enganche = data.get("idMetodoEnganche") or data.get("engancheMetodo")
    cuotas      = data.get("cuotas", [])
    if not id_cliente or not id_cita or monto_total is None:
        return jsonify({"error": "Faltan datos obligatorios"}), 400

    monto_total = float(monto_total)
    enganche = float(enganche or 0)
    if enganche < 0:
        return jsonify({"error": "El enganche no puede ser negativo"}), 400
    if enganche > monto_total:
        return jsonify({"error": "El enganche no puede ser mayor al monto total"}), 400
    if not cuotas and abs(enganche - monto_total) >= 0.01:
        return jsonify({"error": "Solo se permiten 0 cuotas cuando el enganche cubre la totalidad del pago"}), 400
    id_metodo_enganche = int(id_metodo_enganche) if id_metodo_enganche and enganche > 0 else None

    cursor = mysql.connection.cursor()
    try:
        # 1) Crear el registro de pago padre
        if table_has_column("pagos", "enganche_metodo"):
            cursor.execute(
                "INSERT INTO pagos (cliente, cita, total, enganche, enganche_metodo) VALUES (%s, %s, %s, %s, %s)",
                (id_cliente, id_cita, monto_total, enganche, id_metodo_enganche)
            )
        else:
            cursor.execute(
                "INSERT INTO pagos (cliente, cita, total, enganche) VALUES (%s, %s, %s, %s)",
                (id_cliente, id_cita, monto_total, enganche)
            )
        id_pago = cursor.lastrowid

        # 2) Insertar cada cuota con su propio monto e interés
        for cuota in cuotas:
            monto     = float(cuota.get("monto", 0))
            interes   = float(cuota.get("interes", 0))
            vencimiento = cuota.get("vencimiento") or cuota.get("fecha_vencimiento")
            if not vencimiento:
                raise ValueError("Todas las cuotas deben tener fecha de vencimiento")
            vencimiento = datetime.strptime(vencimiento, "%Y-%m-%d").date()
            metodo    = int(cuota.get("idmetodo") or cuota.get("metodo") or 1)
            nota      = (cuota.get("nota") or "").strip()
            comprobante = (cuota.get("comprobante") or "").strip()

            cursor.execute(
                """
                INSERT INTO pagos_cuotas (pago, monto, interes, vencimiento, pagado, metodo, nota, comprobante)
                VALUES (%s, %s, %s, %s, 0, %s, %s, %s)
                """,
                (id_pago, monto, interes, vencimiento, metodo, nota, comprobante)
            )

        mysql.connection.commit()
        return jsonify({"msg": "Plan de pagos guardado correctamente", "id_pago": id_pago}), 201

    except ValueError as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 400

    except Exception as e:
        mysql.connection.rollback()
        print("Error al crear plan de pagos:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/pagos/resumen")
def get_pagos_resumen():
    mes = request.args.get("mes") # Formato YYYY-MM
    tipo_filtro = request.args.get("tipo", "fechapago") # 'fechapago' o 'vencimiento'
    
    if not mes:
        mes = datetime.now().strftime("%Y-%m")
    if tipo_filtro not in ("fechapago", "vencimiento"):
        tipo_filtro = "fechapago"
        
    cursor = mysql.connection.cursor()
    try:
        # Cuotas pagadas en el mes. Siempre se filtran por fecha real de pago.
        cursor.execute("""
            SELECT COUNT(*) as cantidad, COALESCE(SUM(monto), 0) as total
            FROM pagos_cuotas
            WHERE pagado = 1
              AND fechapago IS NOT NULL
              AND DATE_FORMAT(fechapago, %s) = %s
        """, ('%Y-%m', mes))
        cuotas_pagadas_mes = cursor.fetchone() or {"cantidad": 0, "total": 0}

        # Enganches ingresados en el mes. La fecha real del enganche es pagos.fecha.
        cursor.execute("""
            SELECT COUNT(*) as cantidad, COALESCE(SUM(p.enganche), 0) as total
            FROM pagos p
            WHERE COALESCE(p.enganche, 0) > 0
              AND p.fecha IS NOT NULL
              AND DATE_FORMAT(p.fecha, %s) = %s
        """, ('%Y-%m', mes))
        enganches_mes = cursor.fetchone() or {"cantidad": 0, "total": 0}

        pagadas_mes = {
            "cantidad": int(cuotas_pagadas_mes.get("cantidad") or 0) + int(enganches_mes.get("cantidad") or 0),
            "total": float(cuotas_pagadas_mes.get("total") or 0) + float(enganches_mes.get("total") or 0),
            "cuotas": int(cuotas_pagadas_mes.get("cantidad") or 0),
            "enganches": int(enganches_mes.get("cantidad") or 0),
            "total_cuotas": float(cuotas_pagadas_mes.get("total") or 0),
            "total_enganches": float(enganches_mes.get("total") or 0),
        }

        # Cuotas pendientes mes que viene
        y, m = map(int, mes.split('-'))
        m += 1
        if m > 12:
            m = 1
            y += 1
        next_month = f"{y:04d}-{m:02d}"

        cursor.execute("""
            SELECT COUNT(*) as cantidad, SUM(monto) as total
            FROM pagos_cuotas
            WHERE pagado = 0 AND DATE_FORMAT(vencimiento, %s) = %s
        """, ('%Y-%m', next_month))
        pendientes_mes_que_viene = cursor.fetchone()

        # Deuda por cliente
        cursor.execute("""
            SELECT c.id, c.nombre, SUM(pc.monto) as deuda_total
            FROM clientes c
            JOIN pagos p ON p.cliente = c.id
            JOIN pagos_cuotas pc ON pc.pago = p.id
            WHERE pc.pagado = 0
            GROUP BY c.id, c.nombre
            HAVING deuda_total > 0
            ORDER BY deuda_total DESC
        """)
        deuda_por_cliente = cursor.fetchall()

        # Próximos vencimientos
        cursor.execute("""
            SELECT pc.id, c.id as cliente_id, c.nombre as cliente_nombre, 
                   pc.monto, pc.interes,
                   DATE_FORMAT(pc.vencimiento, %s) as vencimiento,
                   p.total as pago_total,
                   pm.metodo as metodo_nombre, pm.color as metodo_color
            FROM pagos_cuotas pc
            JOIN pagos p ON pc.pago = p.id
            JOIN clientes c ON p.cliente = c.id
            LEFT JOIN pagos_metodos pm ON pc.metodo = pm.id
            WHERE pc.pagado = 0
            ORDER BY pc.vencimiento ASC
            LIMIT 50
        """, ('%Y-%m-%d',))
        proximos_vencimientos = cursor.fetchall()
        
        # Filtro de cuotas del mes actual (para mostrar en detalle si es necesario)
        query_cuotas = f"""
            SELECT pc.id, c.id as cliente_id, c.nombre as cliente_nombre, 
                   pc.monto, pc.interes,
                   DATE_FORMAT(pc.vencimiento, %s) as vencimiento,
                   DATE_FORMAT(pc.fechapago, %s) as fechapago,
                   pc.pagado,
                   pm.metodo as metodo_nombre, pm.color as metodo_color
            FROM pagos_cuotas pc
            JOIN pagos p ON pc.pago = p.id
            JOIN clientes c ON p.cliente = c.id
            LEFT JOIN pagos_metodos pm ON pc.metodo = pm.id
            WHERE DATE_FORMAT(pc.{tipo_filtro}, %s) = %s
            ORDER BY pc.vencimiento ASC
        """
        cursor.execute(query_cuotas, ('%Y-%m-%d', '%Y-%m-%d', '%Y-%m', mes))
        cuotas_del_mes = cursor.fetchall()

        cursor.execute("""
            SELECT pc.id, c.id as cliente_id, c.nombre as cliente_nombre,
                   pc.monto, pc.interes,
                   DATE_FORMAT(pc.vencimiento, %s) as vencimiento,
                   DATE_FORMAT(pc.fechapago, %s) as fechapago,
                   pc.pagado,
                   pm.metodo as metodo_nombre, pm.color as metodo_color
            FROM pagos_cuotas pc
            JOIN pagos p ON pc.pago = p.id
            JOIN clientes c ON p.cliente = c.id
            LEFT JOIN pagos_metodos pm ON pc.metodo = pm.id
            WHERE pc.pagado = 1
              AND pc.fechapago IS NOT NULL
              AND DATE_FORMAT(pc.fechapago, %s) = %s
            ORDER BY pc.fechapago DESC, c.nombre ASC
        """, ('%Y-%m-%d', '%Y-%m-%d', '%Y-%m', mes))
        cuotas_pagadas_del_mes = cursor.fetchall()
        # Enganche del mes: planes de pago cuya fecha de enganche cae en el mes seleccionado
        cursor.execute("""
            SELECT COUNT(*) as cantidad, COALESCE(SUM(p.enganche), 0) as total
            FROM pagos p
            WHERE p.enganche > 0
              AND DATE_FORMAT(p.fecha, '%%Y-%%m') = %s
        """, (mes,))
        enganche_mes = cursor.fetchone() or {"cantidad": 0, "total": 0}
        
        
        # Detalle de enganches del mes por cliente
        cursor.execute("""
            SELECT 
                p.id as pago_id,
                c.id as cliente_id,
                c.nombre as cliente_nombre,
                p.enganche,
                pm.metodo as metodo_nombre,
                pm.color as metodo_color,
                DATE_FORMAT(p.fecha, '%%Y-%%m-%%d') as fecha_enganche
            FROM pagos p
            JOIN clientes c ON c.id = p.cliente
            LEFT JOIN pagos_metodos pm ON pm.id = p.enganche_metodo
            WHERE p.enganche > 0
              AND DATE_FORMAT(p.fecha, '%%Y-%%m') = %s
            ORDER BY c.nombre ASC
        """, (mes,))
        enganches_del_mes = cursor.fetchall()

        return jsonify({
            "pagadas_mes": pagadas_mes,
            "pendientes_mes_que_viene": pendientes_mes_que_viene,
            "deuda_por_cliente": deuda_por_cliente,
            "proximos_vencimientos": proximos_vencimientos,
            "cuotas_del_mes": cuotas_del_mes,
            "cuotas_pagadas_del_mes": cuotas_pagadas_del_mes,
            "enganche_mes": enganche_mes,
            "enganches_del_mes": enganches_del_mes,
        }), 200
    except Exception as e:
        print("Error en get_pagos_resumen:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/pagos/metodos")
def get_pagos_metodos():
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id, metodo, color FROM pagos_metodos ORDER BY metodo")
        metodos = cursor.fetchall()
        return jsonify(metodos), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/pagos/metodos")
def crear_pago_metodo():
    data = request.get_json(silent=True) or {}
    metodo = (data.get("metodo") or "").strip().upper()
    color = (data.get("color") or "#f97316").strip()

    if not metodo:
        return jsonify({"error": "Metodo requerido"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "INSERT INTO pagos_metodos (metodo, color) VALUES (%s, %s)",
            (metodo, color),
        )
        mysql.connection.commit()
        return jsonify({"msg": "Metodo de pago creado correctamente"}), 201
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.put("/api/pagos/metodos/<int:id_metodo>")
def actualizar_pago_metodo(id_metodo):
    data = request.get_json(silent=True) or {}
    metodo = (data.get("metodo") or "").strip().upper()
    color = (data.get("color") or "#f97316").strip()

    if not metodo:
        return jsonify({"error": "Metodo requerido"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "UPDATE pagos_metodos SET metodo = %s, color = %s WHERE id = %s",
            (metodo, color, id_metodo),
        )
        actualizado = cursor.rowcount
        mysql.connection.commit()

        if actualizado == 0:
            return jsonify({"error": "Metodo no encontrado"}), 404

        return jsonify({"msg": "Metodo de pago actualizado correctamente"}), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/inspeccion/<int:id_cita>")
def get_inspeccion(id_cita):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT firma_foto_instalacion
            FROM hojas
            WHERE cita = %s
              AND firma_foto_instalacion IS NOT NULL
            ORDER BY id DESC
            LIMIT 1
            """,
            (id_cita,),
        )
        foto_info = cursor.fetchone()
        firma_foto_instalacion = (
            foto_info.get("firma_foto_instalacion") if foto_info else None
        )

        cursor.execute("SELECT tipo FROM citas WHERE id = %s", (id_cita,))
        cita_row = cursor.fetchone()
        cita_tipo = cita_row.get("tipo") if cita_row else None

        cursor.execute("SELECT id, dibujo, firma, notas FROM hojas_inspeccion WHERE cita = %s", (id_cita,))
        inspeccion = cursor.fetchone()
        
        if not inspeccion:
            return jsonify({
                "id": None,
                "items": [],
                "dibujo": None,
                "firma": None,
                "notas": None,
                "firma_foto_instalacion": firma_foto_instalacion,
                "cita_tipo": cita_tipo,
            }), 200
            
        inspeccion_id = inspeccion["id"]
        dibujo = inspeccion.get("dibujo")
        firma  = inspeccion.get("firma")
        notas  = inspeccion.get("notas")
        
        cursor.execute("""
            SELECT 
                hi.id AS item_id,
                hi.producto_id,
                p.descrip AS producto_descrip,
                p.stock AS producto_stock,
                hi.cantidad,
                hi.detalle
            FROM hojas_inspeccion_items hi
            JOIN productos p ON p.id = hi.producto_id
            WHERE hi.inspeccion_id = %s
        """, (inspeccion_id,))
        
        items = cursor.fetchall()
        return jsonify({
            "id": inspeccion_id,
            "items": items,
            "dibujo": dibujo,
            "firma": firma,
            "notas": notas,
            "firma_foto_instalacion": firma_foto_instalacion,
            "cita_tipo": cita_tipo,
        }), 200
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/soportes/<int:id_cita>/finalizar")
def finalizar_soporte(id_cita):
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT
                c.id,
                c.tipo,
                c.estado,
                COALESCE(c.soporte_finalizado, 0) AS soporte_finalizado,
                EXISTS(SELECT 1 FROM hojas h WHERE h.cita = c.id) AS tiene_hoja
            FROM citas c
            WHERE c.id = %s
            FOR UPDATE
            """,
            (id_cita,),
        )
        cita = cursor.fetchone()

        if not cita:
            mysql.connection.rollback()
            return jsonify({"error": "Cita no encontrada"}), 404

        tipo_cita = (cita.get("tipo") or "").strip().lower()
        es_soporte_camaras = "soporte" in tipo_cita
        es_soporte_internet = (
            tipo_cita.startswith("internet") and not bool(cita.get("tiene_hoja"))
        )
        if not es_soporte_camaras and not es_soporte_internet:
            mysql.connection.rollback()
            return jsonify({"error": "Esta cita no corresponde a un soporte"}), 400

        if int(cita.get("soporte_finalizado") or 0) == 1:
            mysql.connection.rollback()
            return jsonify({"error": "Este soporte ya fue finalizado"}), 409

        cursor.execute(
            """
            SELECT id
            FROM hojas_inspeccion
            WHERE cita = %s
            ORDER BY id DESC
            LIMIT 1
            """,
            (id_cita,),
        )
        inspeccion = cursor.fetchone()
        materiales = []

        if inspeccion:
            cursor.execute(
                """
                SELECT producto_id, SUM(cantidad) AS cantidad
                FROM hojas_inspeccion_items
                WHERE inspeccion_id = %s
                GROUP BY producto_id
                """,
                (inspeccion["id"],),
            )
            cantidades = cursor.fetchall()

            for cantidad_info in cantidades:
                cursor.execute(
                    "SELECT id, descrip, stock FROM productos WHERE id = %s FOR UPDATE",
                    (cantidad_info["producto_id"],),
                )
                producto = cursor.fetchone()
                if not producto:
                    raise ValueError(
                        f"Producto {cantidad_info['producto_id']} no encontrado"
                    )
                materiales.append({
                    "producto_id": producto["id"],
                    "descrip": producto["descrip"],
                    "stock": producto["stock"],
                    "cantidad": cantidad_info["cantidad"],
                })

        sin_stock = [
            {
                "id": material["producto_id"],
                "descrip": material["descrip"],
                "solicitado": int(material["cantidad"] or 0),
                "disponible": int(material["stock"] or 0),
            }
            for material in materiales
            if int(material["cantidad"] or 0) > int(material["stock"] or 0)
        ]

        if sin_stock:
            mysql.connection.rollback()
            return jsonify({
                "error": "Stock insuficiente para finalizar el soporte",
                "productos": sin_stock,
            }), 409

        productos_actualizados = []
        for material in materiales:
            cantidad = int(material["cantidad"] or 0)
            if cantidad <= 0:
                continue

            cursor.execute(
                "UPDATE productos SET stock = stock - %s WHERE id = %s",
                (cantidad, material["producto_id"]),
            )
            productos_actualizados.append({
                "id": material["producto_id"],
                "descrip": material["descrip"],
                "cantidad_descontada": cantidad,
                "stock_actual": int(material["stock"] or 0) - cantidad,
            })

        cursor.execute(
            "UPDATE citas SET soporte_finalizado = 1 WHERE id = %s",
            (id_cita,),
        )
        mysql.connection.commit()

        return jsonify({
            "msg": "Soporte finalizado correctamente",
            "productos": productos_actualizados,
        }), 200
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()


@app.post("/api/inspeccion/<int:id_cita>")
def guardar_inspeccion(id_cita):
    # Handle JSON or form-data
    if request.is_json:
        data = request.get_json(silent=True) or {}
        items = data.get("items") or []
        notas = data.get("notas", "")
    else:
        items_str = request.form.get("items", "[]")
        notas = request.form.get("notas", "")
        try:
            items = json.loads(items_str)
        except:
            items = []
            
    archivo_dibujo = request.files.get("dibujo")
    archivo_firma  = request.files.get("firma")
    
    cursor = mysql.connection.cursor()
    try:
        cursor.execute("SELECT id FROM hojas_inspeccion WHERE cita = %s", (id_cita,))
        inspeccion = cursor.fetchone()
        
        if not inspeccion:
            cursor.execute("INSERT INTO hojas_inspeccion (cita, notas) VALUES (%s, %s)", (id_cita, notas or None))
            inspeccion_id = cursor.lastrowid
        else:
            inspeccion_id = inspeccion["id"]
            cursor.execute("UPDATE hojas_inspeccion SET notas = %s WHERE id = %s", (notas or None, inspeccion_id))
            
        carpeta = os.path.join(UPLOADS_DIR, f"cita_{id_cita}")
        if archivo_dibujo or archivo_firma:
            os.makedirs(carpeta, exist_ok=True)

        # Process drawing upload if exists or delete if requested
        eliminar_dibujo = request.form.get("eliminar_dibujo") == "true"
        if archivo_dibujo:
            nombre_seguro = secure_filename(archivo_dibujo.filename)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            nombre_final = f"dibujo_{timestamp}_{nombre_seguro}"
            archivo_dibujo.save(os.path.join(carpeta, nombre_final))
            dibujo_path = f"/uploads/cita_{id_cita}/{nombre_final}"
            cursor.execute("UPDATE hojas_inspeccion SET dibujo = %s WHERE id = %s", (dibujo_path, inspeccion_id))
        elif eliminar_dibujo:
            cursor.execute("UPDATE hojas_inspeccion SET dibujo = NULL WHERE id = %s", (inspeccion_id,))

        # Process signature upload if exists — la firma nunca se puede reemplazar si ya existe
        if archivo_firma:
            cursor.execute("SELECT firma FROM hojas_inspeccion WHERE id = %s", (inspeccion_id,))
            existing = cursor.fetchone()
            if not existing or not existing.get("firma"):
                nombre_seguro_firma = secure_filename(archivo_firma.filename)
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                nombre_final_firma = f"firma_{timestamp}_{nombre_seguro_firma}"
                archivo_firma.save(os.path.join(carpeta, nombre_final_firma))
                firma_path = f"/uploads/cita_{id_cita}/{nombre_final_firma}"
                cursor.execute("UPDATE hojas_inspeccion SET firma = %s WHERE id = %s", (firma_path, inspeccion_id))

            optin_name = request.form.get("optin_name")
            optin_phone = request.form.get("optin_phone")
            optin_service = request.form.get("optin_service") in ("1", "true", "True", True, 1)
            optin_promo = request.form.get("optin_promo") in ("1", "true", "True", True, 1)
            if optin_name and optin_phone:
                cursor.execute("SELECT cliente FROM citas WHERE id = %s", (id_cita,))
                c_row = cursor.fetchone() or {}
                cliente_id = c_row.get("cliente")
                procesar_sms_optin(
                    mysql.connection,
                    cliente_id,
                    id_cita,
                    None,
                    "inspeccion",
                    optin_name,
                    optin_phone,
                    optin_service,
                    optin_promo,
                    request,
                )
            
        cursor.execute("DELETE FROM hojas_inspeccion_items WHERE inspeccion_id = %s", (inspeccion_id,))
        
        if items:
            items_insert = []
            for item in items:
                items_insert.append((
                    inspeccion_id,
                    int(item["producto_id"]),
                    int(item["cantidad"]),
                    item.get("detalle", "")
                ))
                
            cursor.executemany("""
                INSERT INTO hojas_inspeccion_items (inspeccion_id, producto_id, cantidad, detalle)
                VALUES (%s, %s, %s, %s)
            """, items_insert)
            
        mysql.connection.commit()
        return jsonify({"msg": "Hoja de inspeccion guardada exitosamente"}), 200
        
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()


# ==========================================
# ENDPOINTS DE RECLUTAMIENTO Y CAPACITACIÓN
# ==========================================

@app.post("/api/reclutamiento/postular")
def postular_tecnico():
    data = request.get_json(silent=True) or {}
    nombre = (data.get("nombre") or "").strip()
    email = (data.get("email") or "").strip()
    telefono = (data.get("telefono") or "").strip()
    direccion = (data.get("direccion") or "").strip()
    experiencia = (data.get("experiencia") or "").strip()
    respuestas = data.get("respuestas")

    if not nombre or not email or not telefono or not respuestas:
        return jsonify({"error": "Faltan campos obligatorios"}), 400

    cursor = mysql.connection.cursor()
    try:
        # Convert responses to JSON string for MySQL execution
        respuestas_str = json.dumps(respuestas)
        cursor.execute(
            """
            INSERT INTO postulaciones_tecnicos (nombre, email, telefono, direccion, experiencia, respuestas, estado)
            VALUES (%s, %s, %s, %s, %s, %s, 'pendiente')
            """,
            (nombre, email, telefono, direccion, experiencia, respuestas_str)
        )
        mysql.connection.commit()
        return jsonify({"msg": "Postulación recibida con éxito"}), 201
    except Exception as e:
        mysql.connection.rollback()
        print("Error en postular_tecnico:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/reclutamiento/postulaciones")
@jwt_required()
def get_postulaciones():
    claims = get_jwt()
    user_role = (claims.get("user") or {}).get("rol")
    if user_role not in ["administrador", "superadmin", "moderador"]:
        return jsonify({"error": "No autorizado"}), 403

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            """
            SELECT id, nombre, email, telefono, direccion, experiencia, respuestas, estado, comentarios, tecnico_usuario_id,
                   DATE_FORMAT(fecha_postulacion, '%Y-%m-%d %H:%i:%s') as fecha_postulacion,
                   DATE_FORMAT(fecha_evaluacion, '%Y-%m-%d %H:%i:%s') as fecha_evaluacion
            FROM postulaciones_tecnicos
            ORDER BY id DESC
            """
        )
        rows = cursor.fetchall()
        for r in rows:
            if r["respuestas"]:
                try:
                    r["respuestas"] = json.loads(r["respuestas"])
                except Exception:
                    pass
        return jsonify(rows), 200
    except Exception as e:
        print("Error en get_postulaciones:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/reclutamiento/postulaciones/<int:id>/evaluar")
@jwt_required()
def evaluar_postulacion(id):
    claims = get_jwt()
    user_role = (claims.get("user") or {}).get("rol")
    if user_role not in ["administrador", "superadmin"]:
        return jsonify({"error": "No autorizado"}), 403

    data = request.get_json(silent=True) or {}
    estado = data.get("estado") # 'aprobado' o 'rechazado'
    comentarios = (data.get("comentarios") or "").strip()
    crear_usuario = data.get("crear_usuario", False)
    username = (data.get("username") or "").strip().lower()
    password = (data.get("password") or "").strip()

    if estado not in ["aprobado", "rechazado"]:
        return jsonify({"error": "Estado inválido"}), 400

    cursor = mysql.connection.cursor()
    try:
        tecnico_usuario_id = None
        if estado == "aprobado" and crear_usuario:
            if not username or not password:
                return jsonify({"error": "Faltan credenciales del técnico"}), 400

            # Verificar si el usuario ya existe
            cursor.execute("SELECT id FROM auth WHERE `user` = %s", (username,))
            if cursor.fetchone():
                return jsonify({"error": f"El nombre de usuario '{username}' ya está en uso"}), 400

            # Obtener datos de la postulación
            cursor.execute("SELECT nombre FROM postulaciones_tecnicos WHERE id = %s", (id,))
            post = cursor.fetchone()
            if not post:
                return jsonify({"error": "Postulación no encontrada"}), 404

            # Crear usuario técnico
            cursor.execute(
                "INSERT INTO auth (`user`, `password`, fullname, rol, habilitado) VALUES (%s, %s, %s, 'tecnico', 1)",
                (username, generate_password_hash(password), post["nombre"])
            )
            tecnico_usuario_id = cursor.lastrowid

        cursor.execute(
            """
            UPDATE postulaciones_tecnicos
            SET estado = %s, comentarios = %s, tecnico_usuario_id = %s, fecha_evaluacion = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (estado, comentarios, tecnico_usuario_id, id)
        )
        mysql.connection.commit()
        return jsonify({"msg": "Postulación evaluada correctamente", "tecnico_usuario_id": tecnico_usuario_id}), 200
    except Exception as e:
        mysql.connection.rollback()
        print("Error en evaluar_postulacion:", e)
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.get("/api/tecnico/videos-vistos")
@jwt_required()
def get_videos_vistos():
    current_user = get_jwt_identity() # Esto devuelve el id del usuario
    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "SELECT video_id FROM tecnicos_videos_vistos WHERE tecnico_usuario_id = %s",
            (int(current_user),)
        )
        rows = cursor.fetchall()
        video_ids = [r["video_id"] for r in rows]
        return jsonify(video_ids), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.post("/api/tecnico/marcar-video-visto")
@jwt_required()
def marcar_video_visto():
    current_user = get_jwt_identity()
    data = request.get_json(silent=True) or {}
    video_id = (data.get("video_id") or "").strip()

    if not video_id:
        return jsonify({"error": "video_id requerido"}), 400

    cursor = mysql.connection.cursor()
    try:
        cursor.execute(
            "INSERT IGNORE INTO tecnicos_videos_vistos (tecnico_usuario_id, video_id) VALUES (%s, %s)",
            (int(current_user), video_id)
        )
        mysql.connection.commit()
        return jsonify({"msg": "Video marcado como visto"}), 201
    except Exception as e:
        mysql.connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()

@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def servir_frontend(path):
    """Sirve el build de React y permite navegar directamente a rutas del SPA."""
    if path == "api" or path.startswith("api/"):
        return jsonify({"error": "Ruta no encontrada"}), 404

    if path:
        archivo = os.path.join(FRONTEND_DIST_DIR, path)
        if os.path.isfile(archivo):
            return send_from_directory(FRONTEND_DIST_DIR, path)

    index_path = os.path.join(FRONTEND_DIST_DIR, "index.html")
    if not os.path.isfile(index_path):
        return jsonify({
            "error": "Frontend no compilado",
            "detalle": "Ejecuta 'npm run build' dentro de la carpeta frontend."
        }), 503

    response = send_from_directory(FRONTEND_DIST_DIR, "index.html")
    response.headers["Cache-Control"] = "no-cache"
    return response

if __name__ == "__main__":
    app.run(
        debug=True,
        host=os.getenv("FLASK_HOST", "0.0.0.0"),
        port=int(os.getenv("FLASK_PORT", "5000")),
    )

