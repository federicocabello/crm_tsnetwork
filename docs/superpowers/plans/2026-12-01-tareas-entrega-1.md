# Tareas — Entrega 1 (tareas sueltas + permisos por usuario) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tareas de una sola vez (con o sin cliente, asignadas, con estado) visibles en Tareas, Mis tareas e Inicio, con permisos activables por usuario.

**Architecture:** Backend Flask en módulos nuevos con el patrón de `tareas_programadas*.py`. La lógica pura (validación, permisos, transiciones) va separada del SQL para poder probarla sin base de datos. El SQL es crudo con `flask_mysqldb` (`DictCursor`) y las tablas se crean con `asegurar_tabla`. En el frontend React hay una página nueva `/tareas`, cambios en Mis tareas, Inicio y Configuración, y un hook de permisos. La prueba de integración usa una base temporal en el servidor, restaurada desde la copia diaria, sin tocar producción.

**Tech Stack:** Flask 3.0.3, Flask-JWT-Extended 4.7.1, Flask-MySQLdb 2.0.0, MariaDB, pytest; React 19 + TypeScript + Vite + Tailwind, lucide-react.

**Spec:** `docs/superpowers/specs/2026-12-01-tareas-design.md`

## Global Constraints

- Rama de trabajo: `feat/tareas`, creada desde `prod-parity`.
- Las FKs a `auth.id` usan `TINYINT(4)`. Las FKs a `clientes.id` y a `tareas_programadas.id` usan `INT(11)`.
- Las tablas son InnoDB con `utf8mb4_unicode_ci`. Se crean con `CREATE TABLE IF NOT EXISTS` dentro de `asegurar_tabla_*(mysql)`.
- Formatos en la API: fechas `YYYY-MM-DD` y horas `HH:MM`, sin zona horaria (hora local del servidor). En SQL parametrizado, `%` se escapa como `%%`.
- El usuario actual siempre sale de la sesión (`get_jwt_identity()` + su fila en `auth`), nunca del cuerpo de la petición.
- Las rutas nuevas NO se agregan a `READ_PATHS` de `crm_security.py`.
- `superadmin` siempre tiene todos los permisos. `invitado` y las cuentas de solo lectura no tienen ninguno. Ninguno de los dos casos se puede cambiar.
- Asignables: usuarios habilitados con rol `tecnico`, `usuario`, `moderador`, `administrador` o `superadmin` que no sean de solo lectura.
- Textos de la interfaz en español. No se agregan `alert`, `prompt` ni `confirm` nuevos: se usa `ModalConfirm` o un mensaje dentro de la pantalla.
- Las recurrentes no cambian en esta entrega: `tareas_programadas`, `TareasResumen` y la sección morada de Inicio siguen funcionando igual.
- Nada se despliega a producción sin el OK explícito del dueño en el chat.

## Review Focus

- Un técnico manda `PATCH /api/tareas/<id>` de una tarea ajena por API directa → 403 (test en Task 3).
- Asignar a un `invitado`, a un usuario deshabilitado o a la cuenta de solo lectura → 400 (test en Task 3).
- Fechas imposibles (`2026-02-30`, año `0202`) u horas mal formadas → 400 con mensaje, no 500 (test en Task 3).
- Un admin intenta quitarle un permiso a un `superadmin` o darle uno a un `invitado` → 400 (test en Task 2).
- Una tarea cuyo cliente fue borrado (`idcliente` NULL) o sin fecha sigue apareciendo, en "Sin fecha" (test en Task 5, comprobación en Task 7).

---

### Task 1: Arnés de pruebas del backend

**Files:**
- Create: `backend/requirements-dev.txt` (`pytest==8.3.4`)
- Create: `backend/tests/__init__.py`, `backend/tests/conftest.py`
- Create: `backend/pytest.ini` (`testpaths = tests`, `pythonpath = .`)

**Interfaces:**
- Produces: `pytest` corre desde `backend/` sin base de datos ni `.env`. Las pruebas importan solo módulos puros (`permisos_core`, `tareas_core`), nunca `app.py`.

- [ ] **Step 1:** Crear la rama: `git switch -c feat/tareas prod-parity`.
- [ ] **Step 2:** Crear los archivos. `conftest.py` solo define el fixture `hoy`, que devuelve `date(2026, 12, 1)`.
- [ ] **Step 3:** Instalar y correr: `cd backend && python -m pip install -r requirements-dev.txt && python -m pytest -q`. Esperado: `no tests ran` y código de salida 5.
- [ ] **Step 4:** Commit `test: arnés de pytest para el backend`.

### Task 2: Permisos por usuario (núcleo, tabla y API)

**Files:**
- Create: `backend/permisos_core.py` (puro), `backend/permisos.py` (SQL + rutas)
- Modify: `backend/crm_security.py` (exponer solo lectura), `backend/app.py:78` (registrar rutas)
- Test: `backend/tests/test_permisos_core.py`

**Interfaces:**
- Produces (en `permisos_core`):
  - `CATALOGO: list[dict]` = `[{"modulo": "tareas", "titulo": "Tareas", "permisos": [{"clave", "titulo", "descripcion"}]}]`, con las 5 claves del spec: `tareas.acceso`, `tareas.crear`, `tareas.asignar`, `tareas.editar_todas`, `tareas.plantillas`.
  - `DEFAULTS_POR_ROL: dict[str, set[str]]`, exactamente como la tabla del spec:
    - administrador y superadmin: las 5;
    - moderador y usuario: todas menos `tareas.plantillas`;
    - tecnico: `tareas.crear` y `tareas.asignar`;
    - invitado: ninguna.
  - `efectivos(rol: str, solo_lectura: bool, overrides: dict[str, bool]) -> dict[str, bool]`:
    - superadmin → todo True;
    - invitado o solo lectura → todo False;
    - resto → el default del rol, con cada override aplicado encima.
  - `validar_cambios(rol_destino: str, solo_lectura_destino: bool, cambios: dict[str, bool]) -> list[str]`: devuelve un error por cada clave desconocida, por cada permiso que se intente quitar a un superadmin y por cada permiso que se intente dar a un invitado o a una cuenta de solo lectura.
- Produces (en `crm_security`): `es_solo_lectura(user_row: dict) -> bool`, a nivel de módulo.
  - Es True si `user == 'hermes-camaras'` o si el `id` está en la lista del archivo `app.config["CRM_READONLY_IDS_FILE"]`. `install_security` guarda esa ruta en la config.
  - Si esa config no existe (desarrollo), solo es True para `hermes-camaras`.
- Produces (en `permisos`):
  - `asegurar_tabla_permisos(mysql)` crea `usuarios_permisos` con estas columnas:
    - `idusuario TINYINT(4)`, FK a `auth.id` con `ON DELETE CASCADE`;
    - `permiso VARCHAR(60)`;
    - `permitido TINYINT(1) NOT NULL`;
    - `actualizado_por TINYINT(4) NULL`;
    - `actualizado_en TIMESTAMP ON UPDATE`;
    - `PRIMARY KEY (idusuario, permiso)`.
  - `permisos_de(cursor, user_row) -> dict[str, bool]`.
  - `usuario_sesion(cursor) -> dict | None`: fila `id, user, fullname, rol, habilitado` del usuario de la sesión, solo si está habilitado.
  - Rutas:
    - `GET /api/permisos/mios` → `{permisos}`.
    - `GET /api/configuracion/permisos/<int:idusuario>` → `{usuario: {id, fullname, rol}, modulos: [{modulo, titulo, activos, total, permisos: [{clave, titulo, descripcion, valor, por_defecto, editable}]}]}`.
    - `PUT /api/configuracion/permisos/<int:idusuario>` con cuerpo `{permisos: {clave: bool}}`: hace upsert de cada clave con `actualizado_por` y devuelve lo mismo que el GET.
    - Las dos de configuración responden 403 si quien llama no es administrador o superadmin, y 400 `{error}` si `validar_cambios` encuentra errores.

- [ ] **Step 1: Escribir las pruebas que fallan** en `test_permisos_core.py`:
  - `test_defaults_tecnico`: `efectivos("tecnico", False, {})` da True solo en `tareas.crear` y `tareas.asignar`.
  - `test_override_quita`: `efectivos("usuario", False, {"tareas.asignar": False})["tareas.asignar"] is False`.
  - `test_superadmin_siempre_todo`: aunque haya un override en False, todo sigue en True.
  - `test_invitado_y_solo_lectura_nada`: aunque haya un override en True, todo sigue en False.
  - `test_validar_cambios_rechaza`: los tres casos (clave desconocida, superadmin en False, invitado en True) dan un error cada uno. Un cambio válido para un técnico devuelve `[]`.
- [ ] **Step 2:** `python -m pytest tests/test_permisos_core.py -q`. Esperado: FAIL con `ModuleNotFoundError: permisos_core`.
- [ ] **Step 3:** Implementar `permisos_core.py`.
- [ ] **Step 4:** Correr de nuevo la misma prueba. Esperado: PASS.
- [ ] **Step 5:** En `crm_security.py`, implementar `es_solo_lectura` y hacer que `authenticate_api_and_files` la use, sin cambiar su comportamiento. Implementar `permisos.py` y registrarlo en `app.py` junto a `registrar_rutas_tareas_programadas`. Los permisos van en una ruta propia porque el `after_request` de `crm_security` sobrescribe la respuesta de `/api/me`.
- [ ] **Step 6:** Comprobar la sintaxis: `python -c "import ast,sys;[ast.parse(open(f,encoding='utf-8').read()) for f in sys.argv[1:]]" permisos.py crm_security.py app.py`. Después, `python -m pytest -q`. Esperado: sin errores y todo en PASS.
- [ ] **Step 7:** Commit `feat: permisos por usuario (tabla, núcleo y API)`.

### Task 3: Núcleo de tareas (validación, permisos por acción, estados)

**Files:**
- Create: `backend/tareas_core.py` (puro)
- Test: `backend/tests/test_tareas_core.py`

**Interfaces:**
- Consumes: las claves de permiso de Task 2.
- Produces:
  - Constantes:
    - `ESTADOS = ("pendiente","en_curso","hecha","cancelada")`;
    - `PRIORIDADES = ("baja","normal","alta")`;
    - `CATEGORIAS = ("general","internet","camaras")`;
    - `ROLES_ASIGNABLES = {"tecnico","usuario","moderador","administrador","superadmin"}`.
  - `validar_tarea(data: dict, parcial: bool) -> tuple[dict, list[str]]` normaliza y valida cada campo:
    - `titulo`: sin espacios en los extremos, de 1 a 200 caracteres;
    - `notas`;
    - `idcliente`: entero o None;
    - `telefono`: solo dígitos, como máximo 50;
    - `direccion`: como máximo 255 caracteres;
    - `categoria`, `prioridad` y `estado`: uno de los valores de las constantes;
    - `asignado`: entero;
    - `fecha_limite`: formato `%Y-%m-%d`, año 2000 o posterior;
    - `hora`: formato `%H:%M`.
    - Con `parcial=True` solo revisa las claves presentes. Con `parcial=False` exige `titulo` y `asignado`.
  - `asignable(destino: dict | None, solo_lectura: bool) -> bool`: True si el usuario destino existe, está habilitado, tiene un rol de `ROLES_ASIGNABLES` y no es de solo lectura.
  - `puede_crear(yo_id: int, asignado: int, permisos: dict) -> str | None`: exige `tareas.crear`, y además `tareas.asignar` cuando `asignado != yo_id`. Devuelve el motivo del rechazo, o None si se permite.
  - `puede_editar(yo_id: int, tarea: dict, cambios: dict, permisos: dict) -> str | None`:
    - una tarea es propia si su `asignado` o su `creador` es `yo_id`; las ajenas exigen `tareas.editar_todas`;
    - pasar `asignado` a otra persona exige `tareas.asignar`.
  - `aplicar_estado(cambios: dict, yo_id: int, ahora: datetime) -> dict`:
    - con `estado == "hecha"` agrega `completada_en=ahora` y `completada_por=yo_id`;
    - con cualquier otro estado pone esos dos campos en None;
    - se permite cualquier transición, incluido reabrir una tarea.

- [ ] **Step 1: Escribir las pruebas que fallan** en `test_tareas_core.py`:
  - `test_validar_minimo_ok`: `validar_tarea({"titulo":" Revisar IP ","asignado":"3"}, False)` → `({"titulo":"Revisar IP","asignado":3,...}, [])`.
  - `test_validar_requeridos`: sin `titulo`, da un error que menciona "título".
  - `test_fecha_imposible` y `test_fecha_anio_0202`: `fecha_limite` igual a `"2026-02-30"` y a `"0202-11-05"` dan un error cada una.
  - `test_hora_mala`: `"25:00"` da error.
  - `test_enum_invalido`: `prioridad` igual a `"urgente"` da error.
  - `test_asignable`: False para rol `invitado`, para `habilitado=0`, para `solo_lectura=True` y para `None`; True para un `tecnico` habilitado.
  - `test_puede_crear`:
    - un técnico con los permisos de su rol crea para otro → None;
    - con `tareas.asignar` en False crea para otro → devuelve un motivo;
    - crea para sí mismo → None.
  - `test_tecnico_no_edita_ajena`: `puede_editar(5, {"asignado":7,"creador":1}, {"estado":"hecha"}, defaults_tecnico)` devuelve un motivo (no None).
  - `test_edita_propia`: con `asignado == yo_id` → None.
  - `test_aplicar_estado`: "hecha" llena `completada_en` y `completada_por`; "pendiente" los pone en None.
- [ ] **Step 2:** `python -m pytest tests/test_tareas_core.py -q`. Esperado: FAIL con `ModuleNotFoundError`.
- [ ] **Step 3:** Implementar `tareas_core.py`.
- [ ] **Step 4:** Correr de nuevo. Esperado: PASS, y la suite entera en verde.
- [ ] **Step 5:** Commit `feat: núcleo de tareas (validación, permisos y estados)`.

### Task 4: Tabla `tareas` y API

**Files:**
- Create: `backend/tareas.py` (SQL + rutas)
- Modify: `backend/app.py:78` (registrar)

**Interfaces:**
- Consumes: `tareas_core.*`, `permisos.usuario_sesion`, `permisos.permisos_de`, `crm_security.es_solo_lectura`.
- Produces:
  - `asegurar_tabla_tareas(mysql)`: crea la tabla del spec con sus columnas, FKs e índices `(asignado, estado, fecha_limite)`, `(idcliente)` y `UNIQUE (id_plantilla, fecha_generada)`.
  - Forma JSON de una tarea, que usan todos los endpoints y el frontend:
    `{origen:"tarea", id, titulo, notas, idcliente, cliente, telefono, direccion, categoria, prioridad, estado, asignado, asignado_nombre, creador, creador_nombre, fecha_limite, hora, completada_en}`.
    - `cliente` es `clientes.nombre`, o null.
    - `fecha_limite` es `YYYY-MM-DD`, `hora` es `HH:MM` y `completada_en` es `YYYY-MM-DD HH:MM`; las tres pueden ser null.
  - `GET /api/tareas?asignado=&estado=&desde=&hasta=&q=`:
    - exige `tareas.acceso`; si no, 403;
    - `estado` por defecto es `abiertas`: pendiente y en_curso, más las hechas en los últimos 7 días. También acepta `todas` o un estado concreto;
    - `desde` y `hasta` filtran por `fecha_limite`;
    - `q` busca con LIKE en título, notas y nombre del cliente;
    - orden: primero las que tienen fecha (`fecha_limite IS NULL`), luego `fecha_limite`, `hora` e `id`; como máximo 500 filas;
    - responde `{tareas}`.
  - `GET /api/tareas/asignables` → `{usuarios: [{id, fullname, rol}]}`, solo usuarios asignables, ordenados por `fullname`.
  - `GET /api/mis-tareas` → `{tareas, citas}`:
    - `tareas`: las del usuario de la sesión en pendiente o en curso, más las hechas hoy;
    - `citas`: las del usuario, con la misma forma y el mismo SQL que `/api/tareas/registros` (`app.py:851-894`), filtradas en el servidor por `asignado = yo`, sin `estado = 9` ni las eliminadas.
  - `POST /api/tareas`:
    - comprueba `validar_tarea(parcial=False)`, `asignable` y `puede_crear`;
    - si llega `idcliente` y faltan `telefono` o `direccion`, los toma de la última cita no eliminada de ese cliente;
    - `creador` es el usuario de la sesión;
    - responde 201 `{tarea}`.
  - `PATCH /api/tareas/<int:id>`:
    - responde 404 si la tarea no existe;
    - comprueba `validar_tarea(parcial=True)`, `puede_editar`, y `asignable` si cambia `asignado`;
    - aplica `aplicar_estado`;
    - responde 200 `{tarea}`.
  - Errores: 400 `{error: "; ".join(errores)}` y 403 `{error: motivo}`.

- [ ] **Step 1:** Implementar `tareas.py` y registrarlo. Las rutas solo traducen entre HTTP y el núcleo: todas las decisiones están en `tareas_core`.
- [ ] **Step 2:** Comprobar la sintaxis con el comando de Task 2 Step 6 sobre `tareas.py` y `app.py`, y correr `python -m pytest -q`. Esperado: sin errores y todo en PASS.
- [ ] **Step 3:** Commit `feat: tabla tareas y API`.

### Task 5: Prueba de integración en base temporal (servidor, sin tocar producción)

**Files:**
- Create: `deploy/smoke/tareas_smoke.sh`

**Interfaces:**
- Consumes: la API de Tasks 2 y 4, y la copia diaria más reciente, `/var/backups/crm/db-*.sql.gz`.

El script se ejecuta como root en la VM y hace lo siguiente:
1. Levanta un `mariadbd` temporal con socket propio, `--skip-networking` y datadir en `/var/tmp`, como en la prueba de restauración del 30 de noviembre, y carga la copia.
2. Copia el `backend/` de la rama a `/var/tmp/crm-smoke/backend`, con un `.env` temporal que apunta a ese socket y tiene su propia `JWT_SECRET_KEY` aleatoria.
3. Arranca gunicorn con `crm_wsgi:application` en `127.0.0.1:5055`.
4. Inserta en la base temporal 3 usuarios de prueba, con contraseñas aleatorias que solo conoce el script: `smoke_admin` (administrador), `smoke_tec` (tecnico) y `smoke_inv` (invitado).
5. Inicia sesión con cada uno y hace estas comprobaciones con `curl`:
   1. El técnico crea una tarea para sí mismo → 201.
   2. El técnico crea una tarea para el admin → 201.
   3. El admin le quita `tareas.asignar` al técnico con `PUT /api/configuracion/permisos/<id>` → 200. Después, el técnico ya no puede crear tareas para el admin → 403.
   4. El técnico hace PATCH sobre una tarea del admin que no creó → 403.
   5. Asignar a `smoke_inv` → 400.
   6. `fecha_limite` igual a `2026-02-30` → 400.
   7. El técnico pide `GET /api/tareas` → 403, y `GET /api/mis-tareas` → 200, con su tarea y sus citas.
   8. El admin marca una tarea como hecha → `completada_en` deja de ser null.
   9. En `GET /api/tareas` aparecen una tarea cuyo cliente se borró en la base temporal (`cliente: null`) y una tarea sin fecha (`fecha_limite: null`).
   10. Un `PUT` que intenta quitarle un permiso a un superadmin → 400.
6. Imprime `OK` o `FAIL` por cada comprobación y sale con código 1 si alguna falla.
7. Al terminar, haya fallado o no, detiene gunicorn y mariadbd y borra todo lo que hay en `/var/tmp/crm-smoke*`. Con `--keep` deja el entorno levantado para las comprobaciones en navegador de las Tasks 7 a 10.

- [ ] **Step 1:** Escribir el script.
- [ ] **Step 2:** Pedir al dueño el OK para correrlo en la VM. Solo crea y borra cosas en `/var/tmp`, pero es el servidor de producción.
- [ ] **Step 3:** Copiar y ejecutar: `scp deploy/smoke/tareas_smoke.sh root@10.100.1.103:/tmp/ && ssh root@10.100.1.103 'bash /tmp/tareas_smoke.sh <ruta-del-backend-copiado>'`. Esperado: 10 líneas `OK` y código de salida 0. Si algo falla, corregirlo en la tarea correspondiente y repetir.
- [ ] **Step 4:** Commit `test: prueba de integración de tareas en base temporal`.

### Task 6: Frontend — permisos y tipos

**Files:**
- Create: `frontend/src/lib/permisos.ts`, `frontend/src/types/tareas.ts`
- Modify: `frontend/src/auth/AuthContext.tsx` (exponer permisos)

**Interfaces:**
- Produces:
  - `type Tarea`, con la forma JSON de Task 4; `type EstadoTarea`; `type Prioridad`; `type Asignable = {id:number; fullname:string; rol:string}`.
  - `usePermisos(): { puede(clave: string): boolean; cargando: boolean }`. Carga `/api/permisos/mios` una sola vez por sesión y lo guarda en el contexto de auth. Si la respuesta es 403 o hay un error de red, todos los permisos valen false.
  - `agruparPorFecha<T>(items: T[], fecha: (t: T) => string | null, hoy: string): {atrasadas, hoy, manana, proximas, sinFecha}`: función pura. Reutiliza el `fechaKey` y el parseo con `split("-")` que ya usan las páginas actuales.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** `cd frontend && npm run build && npm run lint`. Esperado: sin errores.
- [ ] **Step 3:** Commit `feat(frontend): permisos y tipos de tareas`.

### Task 7: Pantalla Tareas (`/tareas`) y ventana Nueva tarea

**Files:**
- Create: `frontend/src/pages/Tareas.tsx`, `frontend/src/components/NuevaTareaModal.tsx`
- Modify:
  - `frontend/src/main.tsx:126`: `/tareas` deja de redirigir a `/registros` y pasa a ser la página nueva, protegida.
  - `frontend/src/components/Sidebar.tsx:25-34`: el ítem "Tareas" lleva a `/tareas` y solo se muestra si `puede("tareas.acceso")`.
  - `frontend/src/pages/TareasResumen.tsx`: el título pasa a ser "Calendario" y se agrega un enlace "← Tareas".

**Interfaces:**
- Consumes:
  - `usePermisos`, `agruparPorFecha` y `Tarea`, de Task 6;
  - `GET /api/tareas`, `GET /api/tareas/asignables`, `POST /api/tareas` y `PATCH /api/tareas/<id>`, de Task 4;
  - el buscador `GET /api/clientes/buscar?q=`, quitando resultados con el mismo `id`.
- Produces: `<NuevaTareaModal abierta onCerrar onCreada(t: Tarea) asignadoFijo?: number />`. Si el usuario no tiene `tareas.asignar`, el campo "Para quién" queda fijo en él mismo. Task 8 lo reutiliza.

Contenido de la pantalla:
- Cabecera con el botón **Nueva tarea** (si tiene `tareas.crear`) y los enlaces "Calendario" y "Plantillas". "Plantillas" solo aparece con `tareas.plantillas`, y los dos llevan a `/tareas-programadas`.
- Filtros: Persona, Estado (Abiertas, Todas o un estado concreto) y Buscar.
- Grupos: Atrasadas, Hoy, Próximos días, Sin fecha y Hechas recientes, como en el boceto del spec.
- La prioridad se muestra como un punto de color: rojo para alta, gris para normal y azul para baja.
- Cada fila tiene un botón de acción: Empezar, Hecha o Reabrir. "Cancelar" pide confirmación con `ModalConfirm`.
- Los errores de la API se muestran en una franja dentro de la pantalla.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** `npm run build && npm run lint`. Esperado: sin errores.
- [ ] **Step 3:** Comprobar en el navegador contra el backend de la prueba de integración, con estos pasos previos:
  - levantar la Task 5 con `--keep`;
  - abrir el túnel `ssh -L 5055:127.0.0.1:5055`;
  - fijar `VITE_API_BASE_URL=http://localhost:5055`.

  Después, como `smoke_admin`:
  - crear una tarea con cliente y otra sin cliente, y verlas en Hoy y en Sin fecha;
  - pasar una por Empezar, Hecha y Reabrir;
  - comprobar que una tarea cuyo cliente se borró aparece sin nombre de cliente.
- [ ] **Step 4:** Commit `feat(frontend): pantalla Tareas y Nueva tarea`.

### Task 8: Mis tareas con tareas y citas

**Files:**
- Modify: `frontend/src/pages/MisTareasTecnico.tsx` (339 líneas)

**Interfaces:**
- Consumes: `GET /api/mis-tareas`, `PATCH /api/tareas/<id>`, `<NuevaTareaModal>`, `agruparPorFecha`.

Cambios:
- La fuente de datos pasa de `/api/tareas/registros` (más el filtro en el navegador) a `/api/mis-tareas`.
- Citas y tareas se muestran juntas en Atrasadas, Hoy, Mañana y Próximas, más Sin fecha para las tareas. Cada una lleva la etiqueta "Visita" o "Tarea".
- Cada tarea tiene botones grandes, de al menos 44 px de alto: **Empezar**, **Hecha** y, cuando hay datos:
  - Llamar: `tel:`;
  - WhatsApp: `https://wa.me/<dígitos>`;
  - Maps: `https://www.google.com/maps/search/?api=1&query=<dirección>`.
- Las citas funcionan como hoy: llevan a `/inicio?dia=…`.
- Botón **Nueva tarea**, visible si tiene `tareas.crear`.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** `npm run build && npm run lint`. Esperado: sin errores.
- [ ] **Step 3:** Comprobar en el navegador como `smoke_tec`, a 375 px de ancho:
  - ve sus citas y sus tareas;
  - Empezar y Hecha cambian el estado;
  - Nueva tarea funciona;
  - sin `tareas.acceso` no aparece el ítem Tareas en el menú.
- [ ] **Step 4:** Commit `feat(frontend): Mis tareas con tareas y citas`.

### Task 9: Tareas del día en Inicio

**Files:**
- Modify: `frontend/src/pages/Inicio.tsx`. La tarjeta nueva va cerca de la sección de recurrentes (l.1010-1060), sin quitar esa sección.

**Interfaces:**
- Consumes:
  - con `puede("tareas.acceso")`: `GET /api/tareas?desde=D&hasta=D&estado=abiertas`;
  - sin ese permiso: `GET /api/mis-tareas`, filtrando `fecha_limite === D`;
  - `PATCH /api/tareas/<id>`.

Cambios:
- Tarjeta "Tareas del día" con título, persona, prioridad y un botón Hecha.
- Si la llamada responde 403 o falla, la tarjeta no se muestra y no aparece ningún error. Esto cubre a `hermes-camaras`.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** `npm run build && npm run lint`. Esperado: sin errores.
- [ ] **Step 3:** Comprobar en el navegador:
  - como `smoke_admin` y como `smoke_tec`, la tarjeta muestra las tareas correctas del día elegido;
  - la agenda y la sección morada siguen iguales.
- [ ] **Step 4:** Commit `feat(frontend): tareas del día en Inicio`.

### Task 10: Bloque Permisos en Gestión de usuarios

**Files:**
- Create: `frontend/src/components/PermisosUsuario.tsx`
- Modify: `frontend/src/pages/Configuracion.tsx`. Cada fila de usuario recibe un botón "Permisos" junto al selector de rol (l.480-495).

**Interfaces:**
- Consumes: `GET /api/configuracion/permisos/<id>` y `PUT /api/configuracion/permisos/<id>`, de Task 2.
- Produces: `<PermisosUsuario idusuario onCerrar />`, una ventana con:
  - una sección plegable por módulo, con el contador "Activos X de Y";
  - un interruptor por permiso, desactivado cuando `editable` es false, con la nota "Valor por defecto del rol" cuando coincide con `por_defecto`;
  - los botones "Seleccionar todos", "Quitar todos" y Guardar;
  - el error del servidor, si lo hay, mostrado en la misma ventana.

- [ ] **Step 1:** Implementar.
- [ ] **Step 2:** `npm run build && npm run lint`. Esperado: sin errores.
- [ ] **Step 3:** Comprobar en el navegador como `smoke_admin`:
  - quitarle `tareas.asignar` a `smoke_tec`, guardar y recargar: el permiso sigue quitado;
  - como `smoke_tec`, Nueva tarea ya no deja elegir a otra persona;
  - en un superadmin, los interruptores aparecen desactivados.
- [ ] **Step 4:** Commit `feat(frontend): permisos por usuario en Configuración`.

### Task 11: Revisión y despliegue a producción

**Files:**
- Create: `deploy/README-despliegue.md`, con los pasos de abajo para poder repetirlos.

- [ ] **Step 1:** Revisar la rama completa con los agentes de ECC `code-reviewer`, `security-reviewer` y `react-reviewer`. Corregir lo que encuentren y repetir pytest, el build y la prueba de integración.
- [ ] **Step 2:** Subir la rama y abrir un PR de `feat/tareas` hacia `dev` para que lo revisen Mauro o Federico.
- [ ] **Step 3:** Pedir al dueño el OK explícito para desplegar.
- [ ] **Step 4:** En la VM, en este orden:
  1. `systemctl start crm-backup.service`.
  2. Guardar una copia de `backend/*.py` y de `frontend/dist` en `/root/backups/deploy-<fecha>/`.
  3. Copiar al servidor los archivos nuevos y modificados del backend.
  4. Compilar el frontend en local con el mismo `VITE_API_BASE_URL` que usa producción, y copiar `dist/`.
  5. `systemctl restart crm-backend`.
- [ ] **Step 5:** Verificar:
  - `systemctl is-active crm-backend` responde activo y el journal no muestra errores;
  - `/api/me` sin sesión responde 401;
  - en el navegador, con el dueño conectado, cargan Inicio, Tareas, Mis tareas y Configuración → Permisos;
  - se puede crear una tarea de prueba y cancelarla.
- [ ] **Step 6:** Escribir en el README cómo volver atrás: restaurar la copia de `deploy-<fecha>` y reiniciar el servicio. Las tablas nuevas pueden quedarse, porque nada del código anterior las usa.
- [ ] **Step 7:** Marcar el Módulo de Tareas (entrega 1) como hecho en el documento del plan.
