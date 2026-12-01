#!/usr/bin/env bash
# Prueba de integracion del modulo Tareas contra una base TEMPORAL (copia del respaldo mas reciente).
# Uso (como root en la VM):  bash tareas_smoke.sh [--keep] <ruta-del-backend-copiado>
# No toca /home/crm_tsnetwork (solo usa su venv en modo lectura), ni /etc, ni el MariaDB real.
# Todo vive en /var/tmp/crm-smoke*. Sin --keep se borra al terminar (pase o falle).
set -euo pipefail

KEEP=0
SRC=""
for a in "$@"; do
  case "$a" in
    --keep) KEEP=1 ;;
    -h|--help) echo "uso: $0 [--keep] <ruta-del-backend-copiado>"; exit 0 ;;
    *) SRC="$a" ;;
  esac
done

VENV=/home/crm_tsnetwork/backend/venv
PY="$VENV/bin/python"
GUNICORN="$VENV/bin/gunicorn"
BACKUPS=/var/backups/crm
BASE=/var/tmp/crm-smoke
T="$BASE/db"                 # datadir + socket + pid + log del mariadbd temporal
COPY="$BASE/backend"
SOCK="$T/s.sock"
DB_PORT_TMP=3407
GSOCK="$BASE/g.sock"          # gunicorn escucha en un socket unix dentro de $BASE (sin puerto TCP)
API="http://localhost"
SVC_USER=crm-backend          # cuenta de servicio sin privilegios (existe en la VM)
DBNAME=administracion_tsnetwork
BODY="$BASE/body.json"
REQ="$BASE/req.json"
HDR="$BASE/hdr.txt"          # cabecera Authorization (chmod 600): el token nunca va en argv de curl

FAILS=0
SETUP_DONE=0
MADMIN=""

die() { echo "ERROR: $*" >&2; exit 2; }

# kill solo si /proc/<pid>/cmdline contiene "crm-smoke" (evita matar un PID reutilizado o de produccion)
safe_kill() { # pid [senal]
  local pid="$1" sig="${2:-TERM}"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 0
  kill -0 "$pid" 2>/dev/null || return 0
  # acepta el pid si cmdline, cwd o environ lo atan a este entorno (setproctitle puede reescribir cmdline)
  local ok=0 cwd
  tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q 'crm-smoke' && ok=1
  cwd="$(readlink "/proc/$pid/cwd" 2>/dev/null || true)"
  [[ "$cwd" == "$BASE" || "$cwd" == "$BASE"/* ]] && ok=1
  tr '\0' '\n' < "/proc/$pid/environ" 2>/dev/null | grep -qx "UPLOADS_DIR=$BASE/uploads" && ok=1
  [[ "$ok" == 1 ]] || return 0
  kill "-$sig" "$pid" 2>/dev/null || true
}

stop_all() {
  if [[ -f "$BASE/g.pid" ]]; then
    local g; g="$(cat "$BASE/g.pid" 2>/dev/null || true)"
    safe_kill "$g" TERM
    for _ in $(seq 1 20); do kill -0 "$g" 2>/dev/null || break; sleep 0.5; done
    safe_kill "$g" KILL
    sleep 0.5
  fi
  if [[ -S "$SOCK" && -n "$MADMIN" ]]; then "$MADMIN" --no-defaults -S "$SOCK" shutdown 2>/dev/null || true; fi
  if [[ -f "$T/p.pid" ]]; then
    local p; p="$(cat "$T/p.pid" 2>/dev/null || true)"
    if [[ -n "$p" ]]; then
      for _ in $(seq 1 20); do kill -0 "$p" 2>/dev/null || break; sleep 0.5; done
      safe_kill "$p" TERM
      sleep 1
      safe_kill "$p" KILL
    fi
  fi
}

cleanup() {
  local rc=$?
  set +e
  # codigo 1 = alguna comprobacion fallo; cualquier otro aborto es error de preparacion (2)
  if [[ $rc -ne 0 && $FAILS -eq 0 ]]; then rc=2; fi
  if [[ "$KEEP" == 1 && "$SETUP_DONE" == 1 ]]; then
    echo
    echo "--keep: entorno temporal LEVANTADO (no es produccion)."
    echo "  API:          socket unix $GSOCK   (gunicorn, pid en $BASE/g.pid)"
    echo "                ej.: curl --unix-socket $GSOCK -X POST -H 'Content-Type: application/json' --data '{}' http://localhost/api/login"
    echo "  MariaDB:      127.0.0.1:$DB_PORT_TMP  socket $SOCK  (pid en $T/p.pid)"
    echo "  Credenciales: $BASE/credentials  (solo root, chmod 600)"
    echo "  Para detener y borrar todo:"
    echo "    kill \$(cat $BASE/g.pid); $MADMIN --no-defaults -S $SOCK shutdown; rm -rf $BASE"
  else
    stop_all
    rm -rf "$BASE"
  fi
  exit $rc
}

# ---------------------------------------------------------------- comprobaciones previas
[[ $EUID -eq 0 ]] || die "ejecutar como root"
[[ -n "$SRC" && -f "$SRC/app.py" && -f "$SRC/crm_wsgi.py" ]] || die "indique la ruta del backend copiado (debe contener app.py y crm_wsgi.py)"
SRC="$(cd "$SRC" && pwd -P)"
case "$SRC" in
  /home/crm_tsnetwork|/home/crm_tsnetwork/*) die "SRC no puede estar bajo /home/crm_tsnetwork: use una copia limpia del backend (p. ej. git archive/rsync a /var/tmp)" ;;
esac
[[ -x "$PY" && -x "$GUNICORN" ]] || die "no encuentro el venv de produccion en $VENV"
id "$SVC_USER" >/dev/null 2>&1 || die "no existe la cuenta de servicio $SVC_USER"
# el venv de produccion se ejecuta como root: debe ser de root y no escribible por grupo/otros
for f in "$VENV" "$VENV/bin" "$PY" "$GUNICORN"; do
  st="$(stat -L -c '%U %a' "$f" 2>/dev/null || true)"
  own="${st%% *}"; mode="${st##* }"
  [[ "$own" == root && "$mode" =~ ^[0-7]+$ ]] || die "$f no es de root ($st): no uso este venv"
  (( (8#$mode & 8#022) == 0 )) || die "$f es escribible por grupo/otros ($st): no uso este venv"
done

MARIADBD="$(command -v mariadbd || command -v mysqld || true)"
MCLIENT_BIN="$(command -v mariadb || command -v mysql || true)"
MADMIN="$(command -v mariadb-admin || command -v mysqladmin || true)"
MINSTALL="$(command -v mariadb-install-db || command -v mysql_install_db || true)"
[[ -n "$MARIADBD" && -n "$MCLIENT_BIN" && -n "$MADMIN" && -n "$MINSTALL" ]] || die "faltan binarios de MariaDB"

DUMP="$(ls -t "$BACKUPS"/db-*.sql.gz 2>/dev/null | head -n 1 || true)"
[[ -n "$DUMP" && -s "$DUMP" ]] || die "no hay copia en $BACKUPS/db-*.sql.gz"

command -v ss >/dev/null 2>&1 || die "falta el comando ss (iproute2)"
mc() { "$MCLIENT_BIN" --no-defaults "$@"; }
port_busy() { ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]$1\$"; }
if port_busy "$DB_PORT_TMP"; then die "el puerto $DB_PORT_TMP ya esta en uso"; fi

# ---------------------------------------------------------------- 1. mariadbd temporal
umask 077
# reclamo atomico de $BASE: si existe (otra corrida o --keep previo) se aborta SIN limpiar nada
mkdir "$BASE" 2>/dev/null || die "$BASE ya existe (otra corrida activa o resto; detengala y borre /var/tmp/crm-smoke* a mano)"
trap cleanup EXIT
mkdir -p "$T" "$BASE/uploads"
chmod 755 "$BASE"
chown mysql:mysql "$T"
echo ">> iniciando mariadbd temporal con la copia $(basename "$DUMP")"
"$MINSTALL" --no-defaults --basedir=/usr --user=mysql --datadir="$T/data" --auth-root-authentication-method=socket >"$T/install.log" 2>&1 \
  || { tail -n 20 "$T/install.log" >&2; die "fallo mariadb-install-db"; }
setsid nohup "$MARIADBD" --no-defaults --basedir=/usr --skip-log-bin --skip-name-resolve --user=mysql --datadir="$T/data" --socket="$SOCK" --pid-file="$T/p.pid" \
  --log-error="$T/err.log" --bind-address=127.0.0.1 --port="$DB_PORT_TMP" \
  --innodb-buffer-pool-size=64M --max-connections=30 >/dev/null 2>&1 &
for _ in $(seq 1 60); do
  if [[ -S "$SOCK" ]] && mc -S "$SOCK" -e 'SELECT 1' >/dev/null 2>&1; then break; fi
  sleep 1
done
mc -S "$SOCK" -e 'SELECT 1' >/dev/null 2>&1 || { tail -n 20 "$T/err.log" >&2; die "mariadbd temporal no arranco"; }

sql() { mc -S "$SOCK" -N -B "$DBNAME" "$@"; }

mc -S "$SOCK" -e "CREATE DATABASE \`$DBNAME\` DEFAULT CHARACTER SET utf8mb4"
echo ">> cargando la copia en la base temporal"
gunzip -c "$DUMP" | mc -S "$SOCK" "$DBNAME" || die "fallo la carga de la copia"

# usuario de BD para la app (contrasena aleatoria, solo vive en este script y en el .env temporal)
DBUSER=smoke_app
DBPASS="$(openssl rand -hex 16)"
mc -S "$SOCK" <<SQL
CREATE USER '$DBUSER'@'127.0.0.1' IDENTIFIED BY '$DBPASS';
CREATE USER '$DBUSER'@'localhost' IDENTIFIED BY '$DBPASS';
GRANT ALL ON \`$DBNAME\`.* TO '$DBUSER'@'127.0.0.1';
GRANT ALL ON \`$DBNAME\`.* TO '$DBUSER'@'localhost';
FLUSH PRIVILEGES;
SQL

# ---------------------------------------------------------------- 2. copia del backend + .env temporal
echo ">> copiando el backend a $COPY"
cp -a "$SRC" "$COPY"
rm -rf "$COPY/venv" "$COPY/.env" "$COPY/__pycache__"
mkdir -p "$BASE/frontend/dist"
echo '<!doctype html><title>smoke</title>' > "$BASE/frontend/dist/index.html"
JWT="$(openssl rand -hex 32)"
cat > "$COPY/.env" <<ENV
DB_HOST=127.0.0.1
DB_PORT=$DB_PORT_TMP
DB_USER=$DBUSER
DB_PASSWORD=$DBPASS
DB_NAME=$DBNAME
JWT_SECRET_KEY=$JWT
UPLOADS_DIR=$BASE/uploads
ENV
chmod 600 "$COPY/.env"
# la app corre como cuenta sin privilegios: solo lee su copia y escribe en uploads
chown -R "$SVC_USER:$SVC_USER" "$COPY" "$BASE/uploads" "$BASE/frontend"

# ---------------------------------------------------------------- 4. usuarios de prueba (antes de arrancar la app)
PW_ADMIN="$(openssl rand -hex 16)"; PW_TEC="$(openssl rand -hex 16)"
PW_INV="$(openssl rand -hex 16)";   PW_SUP="$(openssl rand -hex 16)"
hash_pw() { PW="$1" PYTHONDONTWRITEBYTECODE=1 "$PY" -I -B -c 'import os; from werkzeug.security import generate_password_hash as g; print(g(os.environ["PW"], method="scrypt"))'; }
H_ADMIN="$(hash_pw "$PW_ADMIN")"; H_TEC="$(hash_pw "$PW_TEC")"
H_INV="$(hash_pw "$PW_INV")";     H_SUP="$(hash_pw "$PW_SUP")"

MAXID="$(sql -e 'SELECT COALESCE(MAX(id),0) FROM auth')"
ID_ADMIN=$((MAXID+1)); ID_TEC=$((MAXID+2)); ID_INV=$((MAXID+3)); ID_SUP=$((MAXID+4))
(( ID_SUP <= 127 )) || die "auth.id es TINYINT: no hay ids libres para los usuarios de prueba"
sql <<SQL
INSERT INTO auth (id, \`user\`, \`password\`, fullname, rol, habilitado) VALUES
  ($ID_ADMIN, 'smoke_admin', '$H_ADMIN', 'Smoke Admin',      'administrador', 1),
  ($ID_TEC,   'smoke_tec',   '$H_TEC',   'Smoke Tecnico',    'tecnico',       1),
  ($ID_INV,   'smoke_inv',   '$H_INV',   'Smoke Invitado',   'invitado',      1),
  ($ID_SUP,   'smoke_super', '$H_SUP',   'Smoke Superadmin', 'superadmin',    1);
SQL

# cliente y cita de prueba para el tecnico (filas validas segun el esquema real); un fallo aborta la preparacion
CID_CITA="$(sql <<SQL
INSERT INTO clientes (nombre, fecha, agente) VALUES ('SMOKE CLIENTE CITA', NOW(), $ID_ADMIN);
SET @cid = LAST_INSERT_ID();
INSERT INTO citas (cliente, dia, hora, creador, tipo, estado, asignado, notas, telefono, domicilio)
SELECT @cid, CURDATE(), '10:00:00', $ID_ADMIN, 'internet', MIN(id), $ID_TEC, '', '5551234567', 'CALLE SMOKE 1'
FROM citas_estados WHERE id <> 9;
SELECT @cid;
SQL
)" || die "no pude sembrar el cliente/cita de prueba (ver error de MariaDB arriba)"
[[ "$CID_CITA" =~ ^[1-9][0-9]*$ ]] || die "cliente de prueba para la cita no creado"
[[ "$(sql -e "SELECT COUNT(*) FROM citas WHERE asignado=$ID_TEC AND cliente=$CID_CITA")" -ge 1 ]] || die "la cita de prueba no se inserto (citas_estados sin id distinto de 9?)"
CITA_OK=1

# ---------------------------------------------------------------- 3. gunicorn
echo ">> arrancando gunicorn en el socket $GSOCK como $SVC_USER"
(
  cd "$COPY"
  export DB_HOST=127.0.0.1 DB_PORT="$DB_PORT_TMP" DB_USER="$DBUSER" DB_PASSWORD="$DBPASS" DB_NAME="$DBNAME"
  export JWT_SECRET_KEY="$JWT" UPLOADS_DIR="$BASE/uploads" PYTHONDONTWRITEBYTECODE=1
  setsid nohup "$PY" -I -B "$GUNICORN" --chdir "$COPY" --bind "unix:$GSOCK" --workers 1 \
    --user "$SVC_USER" --group "$SVC_USER" --pid "$BASE/g.pid" --error-logfile "$BASE/g.log" crm_wsgi:application >/dev/null 2>&1 &
)
UP=0
for _ in $(seq 1 60); do
  c="$(curl -s --unix-socket "$GSOCK" -o /dev/null -w '%{http_code}' --max-time 3 -X POST -H 'Content-Type: application/json' --data '{}' "$API/api/login" || true)"
  if [[ "$c" == 400 ]]; then UP=1; break; fi
  sleep 1
done
[[ "$UP" == 1 ]] || { tail -n 30 "$BASE/g.log" 2>/dev/null >&2 || true; die "gunicorn no respondio"; }
chmod 644 "$BASE/g.pid" 2>/dev/null || true

# ---------------------------------------------------------------- helpers HTTP / JSON
CODE=000
# pj MODO args... : lee $BODY y recorre rutas FIJAS (argv separados); nunca evalua texto de la respuesta.
#   get k1 k2..        valor (True/False/None/texto)       len k1 k2..      longitud
#   nonnull k1 k2..    True si el valor no es null         contains K SUB   True si SUB esta en d[K]
#   hasid LISTA ID     True si algun elemento tiene id==ID
#   fieldnull LISTA ID F1 [F2..]  True si el elemento con id==ID tiene todos esos campos null
pj() { PYTHONDONTWRITEBYTECODE=1 "$PY" -I -B -c 'import sys, json
def walk(d, ks):
    for k in ks:
        d = d[int(k)] if isinstance(d, list) else d[k]
    return d
try:
    d = json.load(open(sys.argv[1]))
    m, a = sys.argv[2], sys.argv[3:]
    if m == "get": r = walk(d, a)
    elif m == "len": r = len(walk(d, a))
    elif m == "nonnull": r = walk(d, a) is not None
    elif m == "contains": r = a[1] in d[a[0]]
    elif m == "hasid": r = any(t["id"] == int(a[1]) for t in d[a[0]])
    elif m == "fieldnull":
        t = [t for t in d[a[0]] if t["id"] == int(a[1])][0]
        r = all(t[f] is None for f in a[2:])
    else: raise ValueError(m)
    print(r)
except Exception:
    print("ERR")' "$BODY" "$@"; }

isid() { [[ "${1:-}" =~ ^[0-9]+$ ]]; }

# req METHOD RUTA TOKEN [JSON]  -> deja CODE y $BODY
req() {
  local m="$1" p="$2" t="${3:-}" d="${4:-}"
  local a=(-s --unix-socket "$GSOCK" -o "$BODY" -w '%{http_code}' -X "$m" --max-time 20 -H 'Content-Type: application/json')
  if [[ -n "$t" ]]; then printf 'Authorization: Bearer %s\n' "$t" > "$HDR"; chmod 600 "$HDR"; a+=(-H "@$HDR"); fi
  if [[ -n "$d" ]]; then printf '%s' "$d" > "$REQ"; a+=(--data-binary "@$REQ"); fi
  CODE="$(curl "${a[@]}" "$API$p" || true)"
  if [[ -z "$CODE" ]]; then CODE=000; fi
  rm -f "$HDR"
}

login() { # usuario contrasena -> imprime el token (nunca la contrasena)
  local body
  body="$(U="$1" PW="$2" "$PY" -I -c 'import os, json; print(json.dumps({"user": os.environ["U"], "password": os.environ["PW"]}))')"
  req POST /api/login "" "$body"
  [[ "$CODE" == 200 ]] || die "login de $1 fallo (HTTP $CODE)"
  pj get access_token
}

pass() { echo "OK $1 $2"; }
bad()  { echo "FAIL $1 $2 (got $3)"; FAILS=$((FAILS+1)); }
errmsg() { local e; e="$(pj get error)"; e="$(printf '%s' "${e:0:100}" | tr -cd '[:print:]')"; echo "$e"; }
expect() { # n desc codigo_esperado
  if [[ "$CODE" == "$3" ]]; then pass "$1" "$2"; else bad "$1" "$2" "HTTP $CODE, esperado $3: $(errmsg)"; fi
}

# login corre en subshell: si falla, die solo sale del subshell; se comprueba el token vacio
TOK_ADMIN="$(login smoke_admin "$PW_ADMIN")" || die "login smoke_admin"
TOK_TEC="$(login smoke_tec "$PW_TEC")" || die "login smoke_tec"
TOK_INV="$(login smoke_inv "$PW_INV")" || die "login smoke_inv"
[[ -n "$TOK_ADMIN" && -n "$TOK_TEC" && -n "$TOK_INV" ]] || die "login sin token"
SETUP_DONE=1
{
  echo "smoke_admin $PW_ADMIN"; echo "smoke_tec $PW_TEC"; echo "smoke_inv $PW_INV"; echo "smoke_super $PW_SUP"
} > "$BASE/credentials"
chmod 600 "$BASE/credentials"
echo ">> entorno listo; ejecutando comprobaciones"

# ---------------------------------------------------------------- 5. comprobaciones
# 1) el tecnico crea una tarea para si mismo -> 201
req POST /api/tareas "$TOK_TEC" "{\"titulo\":\"smoke tec propia\",\"asignado\":$ID_TEC}"
expect 1 "tecnico crea tarea para si mismo" 201
T1="$(pj get tarea id)"
if ! isid "$T1"; then bad 1 "id de tarea no numerico en la respuesta" "?"; T1=""; fi

# 2) el tecnico crea una tarea para el admin -> 201
req POST /api/tareas "$TOK_TEC" "{\"titulo\":\"smoke tec a admin\",\"asignado\":$ID_ADMIN}"
expect 2 "tecnico crea tarea para el admin" 201

# tarea del admin, creada por el admin (la usa el check 4)
req POST /api/tareas "$TOK_ADMIN" "{\"titulo\":\"smoke admin propia\",\"asignado\":$ID_ADMIN}"
TADM="$(pj get tarea id)"
isid "$TADM" || TADM=""

# 11 (se ejecuta aqui, con tareas.asignar aun activo) asignables del tecnico: varios usuarios
req GET /api/tareas/asignables "$TOK_TEC"
NU="$(pj len usuarios)"
C11="$CODE"

# 3) el admin quita tareas.asignar al tecnico -> 200; luego el tecnico ya no puede asignar al admin -> 403
req PUT "/api/configuracion/permisos/$ID_TEC" "$TOK_ADMIN" '{"permisos":{"tareas.asignar":false}}'
C3A="$CODE"; E3A="$(errmsg)"
req POST /api/tareas "$TOK_TEC" "{\"titulo\":\"smoke tec sin permiso\",\"asignado\":$ID_ADMIN}"
if [[ "$C3A" == 200 && "$CODE" == 403 ]]; then pass 3 "quitar tareas.asignar (200) y luego crear para el admin (403)"
else bad 3 "quitar tareas.asignar y luego crear para el admin" "PUT $C3A ($E3A), POST $CODE ($(errmsg))"; fi

# 4) el tecnico hace PATCH sobre una tarea del admin que no creo -> 403
if [[ -z "$TADM" ]]; then bad 4 "tecnico no puede editar tarea ajena del admin" "no se obtuvo un id numerico de la tarea del admin"
else
  req PATCH "/api/tareas/$TADM" "$TOK_TEC" '{"titulo":"smoke intento ajeno"}'
  expect 4 "tecnico no puede editar tarea ajena del admin" 403
fi

# 5) asignar a smoke_inv -> 400 (el admin si tiene permiso, asi se llega a la validacion del destino)
req POST /api/tareas "$TOK_ADMIN" "{\"titulo\":\"smoke a invitado\",\"asignado\":$ID_INV}"
expect 5 "asignar a invitado" 400

# 6) fecha_limite inexistente -> 400
req POST /api/tareas "$TOK_ADMIN" "{\"titulo\":\"smoke fecha mala\",\"asignado\":$ID_ADMIN,\"fecha_limite\":\"2026-02-30\"}"
expect 6 "fecha_limite 2026-02-30" 400

# 7) tecnico: GET /api/tareas -> 403; GET /api/mis-tareas -> 200 con su tarea y sus citas
req GET /api/tareas "$TOK_TEC"
C7A="$CODE"
req GET /api/mis-tareas "$TOK_TEC"
C7B="$CODE"
if [[ -n "$T1" ]]; then TIENE="$(pj hasid tareas "$T1")"; else TIENE="sin-id"; fi
NCITAS="$(pj len citas)"
if [[ "$CITA_OK" == 0 ]]; then
  echo "WARN cita no sembrada: no se puede verificar que mis-tareas devuelva citas"
  bad 7 "tecnico /api/tareas y /api/mis-tareas" "cita de prueba no sembrada (GET tareas $C7A, mis-tareas $C7B, tarea=$TIENE, citas=$NCITAS)"
elif [[ "$C7A" == 403 && "$C7B" == 200 && "$TIENE" == True && "$NCITAS" =~ ^[0-9]+$ ]] && (( NCITAS >= 1 )); then
  pass 7 "tecnico: /api/tareas 403; /api/mis-tareas 200 con su tarea y $NCITAS cita(s)"
else
  bad 7 "tecnico /api/tareas y /api/mis-tareas" "GET tareas $C7A, mis-tareas $C7B, tarea=$TIENE, citas=$NCITAS (cita sembrada=$CITA_OK)"
fi

# 8) el admin marca una tarea como hecha -> completada_en deja de ser null
if [[ -z "$T1" ]]; then bad 8 "admin marca tarea hecha" "no se obtuvo un id numerico de la tarea"
else
  req PATCH "/api/tareas/$T1" "$TOK_ADMIN" '{"estado":"hecha"}'
  CE="$(pj nonnull tarea completada_en)"
  if [[ "$CODE" == 200 && "$CE" == True ]]; then pass 8 "admin marca tarea hecha, completada_en no nulo"
  else bad 8 "admin marca tarea hecha" "HTTP $CODE, completada_en no nulo=$CE"; fi
fi

# 9) tarea con cliente borrado (cliente null) y tarea sin fecha (fecha_limite null) en GET /api/tareas
CID="$(sql <<SQL | tail -n 1 || true
INSERT INTO clientes (nombre, fecha, agente) VALUES ('Smoke Cliente Temporal', NOW(), $ID_ADMIN);
SELECT LAST_INSERT_ID();
SQL
)"
if [[ "$CID" =~ ^[1-9][0-9]*$ ]]; then
  req POST /api/tareas "$TOK_ADMIN" "{\"titulo\":\"smoke cliente borrado\",\"asignado\":$ID_ADMIN,\"idcliente\":$CID,\"fecha_limite\":\"2099-01-01\"}"
  C9A="$CODE"; T9A="$(pj get tarea id)"; N9A="$(pj get tarea cliente)"
  req POST /api/tareas "$TOK_ADMIN" "{\"titulo\":\"smoke sin fecha\",\"asignado\":$ID_ADMIN}"
  C9B="$CODE"; T9B="$(pj get tarea id)"
  if ! isid "$T9A" || ! isid "$T9B"; then
    sql -e "DELETE FROM clientes WHERE id=$CID" >/dev/null 2>&1 || true
    bad 9 "cliente borrado / sin fecha en listado" "id de tarea no numerico en la respuesta (creaciones $C9A/$C9B)"
  elif sql -e "DELETE FROM clientes WHERE id=$CID" >/dev/null 2>&1; then
    req GET "/api/tareas?estado=todas" "$TOK_ADMIN"
    A="$(pj fieldnull tareas "$T9A" cliente idcliente)"
    B="$(pj fieldnull tareas "$T9B" fecha_limite)"
    if [[ "$C9A" == 201 && "$N9A" == "Smoke Cliente Temporal" && "$C9B" == 201 && "$CODE" == 200 && "$A" == True && "$B" == True ]]; then
      pass 9 "tarea con cliente borrado (cliente null) y tarea sin fecha (fecha_limite null) en el listado"
    else
      bad 9 "cliente borrado / sin fecha en listado" "creaciones $C9A/$C9B, nombre previo='$N9A', GET $CODE, cliente_null=$A, fecha_null=$B"
    fi
  else
    bad 9 "cliente borrado / sin fecha en listado" "no pude borrar el cliente temporal de la base temporal"
  fi
else
  bad 9 "cliente borrado / sin fecha en listado" "no pude crear un cliente temporal en la base temporal"
fi

# 10) PUT que intenta quitarle un permiso a un superadmin -> 400
req PUT "/api/configuracion/permisos/$ID_SUP" "$TOK_ADMIN" '{"permisos":{"tareas.acceso":false}}'
expect 10 "quitar permiso a superadmin" 400

# 11) smoke_tec: GET /api/tareas/asignables -> 200 y contiene usuarios (medido en el paso anterior al check 3)
if [[ "$C11" == 200 && "$NU" =~ ^[0-9]+$ ]] && (( NU >= 2 )); then pass 11 "asignables del tecnico: 200 con $NU usuario(s)"
else bad 11 "asignables del tecnico" "HTTP $C11, usuarios=$NU"; fi

# 12) cliente con cita: sin telefono/direccion se derivan de la ultima cita; idcliente + telefono valido -> 400 con "toman del cliente" (regla 3FN)
req POST /api/tareas "$TOK_ADMIN" "{\"titulo\":\"smoke contacto de cita\",\"asignado\":$ID_ADMIN,\"idcliente\":$CID_CITA}"
C12A="$CODE"; TEL="$(pj get tarea telefono)"; DIR="$(pj get tarea direccion)"
req POST /api/tareas "$TOK_ADMIN" "{\"titulo\":\"smoke tel malo\",\"asignado\":$ID_ADMIN,\"idcliente\":$CID_CITA,\"telefono\":\"5559999999\"}"
C12B="$CODE"; M12="$(pj contains error "toman del cliente")"
if [[ "$C12A" == 201 && "$TEL" == 5551234567 && "$DIR" == "CALLE SMOKE 1" && "$C12B" == 400 && "$M12" == True ]]; then
  pass 12 "tarea con cliente toma telefono y direccion de la cita; idcliente + telefono -> 400 (regla 3FN)"
else
  bad 12 "contacto derivado de la ultima cita" "POST $C12A telefono='$TEL' direccion='$DIR'; idcliente+telefono -> $C12B, mensaje 3FN=$M12"
fi

# ---------------------------------------------------------------- 6. resultado
echo
if (( FAILS > 0 )); then echo "RESULTADO: $FAILS comprobacion(es) FALLARON"; exit 1; fi
echo "RESULTADO: todas las comprobaciones OK"
exit 0
