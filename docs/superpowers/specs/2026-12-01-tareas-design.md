# Módulo de Tareas — diseño

Fecha: 2026-12-01 · Rama base: `prod-parity` (= `dev` + archivos de producción)

## Para qué

Hoy el CRM solo tiene tareas **recurrentes** (`tareas_programadas`), que se calculan al vuelo y no se guardan. No existe una tarea "de una sola vez", nadie puede marcar una tarea como hecha y el técnico no ve las tareas en *Mis tareas*. El dueño quiere algo parecido a ManageIt: tareas simples, con o sin cliente, asignadas a un técnico, que el técnico vea en su lista y marque como hechas, con pantallas menos revueltas.

## Objetivos

- Crear tareas de una sola vez: título, notas, cliente opcional, persona asignada, fecha límite (y hora opcional), prioridad.
- Estados: Pendiente → En curso → Hecha, o Cancelada.
- El técnico ve sus tareas junto a sus citas en *Mis tareas*, agrupadas en Atrasadas · Hoy · Mañana · Próximas, y las mueve de estado con botones grandes.
- La oficina ve todas las tareas en una sola pantalla, filtrable por persona y estado.
- Las recurrentes existentes pasan a ser **plantillas** que generan tareas reales, para que también se puedan marcar como hechas.

## Fuera de alcance (por ahora)

- Lista de pasos, fotos y comentarios dentro de la tarea (se agregan después sobre la misma tabla).
- Notificaciones por SMS, WhatsApp o push.
- Ficha única de cliente y unión de clientes duplicados (otro proyecto de la Fase 2).
- Pasar la base de datos a Alembic.

## Lo que sería un fracaso aunque funcione

- Que las tareas internas aparezcan como citas o creen clientes falsos.
- Que el técnico tenga que entrar a la agenda de escritorio para marcar una tarea.
- Que la pantalla nueva sea tan revuelta como la de hoy.
- Romper la agenda, *Mis tareas* o las recurrentes actuales durante el cambio.

## Enfoques considerados

- **A. Ampliar `tareas_programadas`** con frecuencia "una vez" y una tabla de días hechos. Rápido, pero mantiene el modelo "calculado al vuelo" y complica estados y comentarios. Descartado.
- **B. Tabla `tareas` nueva + plantillas que generan tareas (elegido por el dueño).** Modelo simple, cada tarea es una fila con estado; base para pasos y comentarios después.
- **C. Guardar tareas como citas.** Mezcla tareas internas con la agenda de clientes. Descartado.

## Diseño

### Datos

Tabla nueva `tareas` (InnoDB, utf8mb4_unicode_ci), creada con el mismo patrón `asegurar_tabla(mysql)` que usa `tareas_programadas` *(decisión del constructor: es el patrón vigente; Alembic llega en la Fase 0)*:

| Columna | Tipo | Notas |
|---|---|---|
| `id` | INT AUTO_INCREMENT PK | |
| `titulo` | VARCHAR(200) NOT NULL | |
| `notas` | TEXT NULL | |
| `idcliente` | INT NULL, FK `clientes.id` ON DELETE SET NULL | opcional |
| `telefono` | VARCHAR(50) NULL | contacto propio de la tarea, **solo si no tiene cliente** (por ejemplo, las generadas desde plantillas, que guardan el contacto como texto) |
| `direccion` | VARCHAR(255) NULL | igual, para el botón Maps |

**Normalización (decidido por el dueño, 3FN):** si la tarea tiene `idcliente`, `telefono` y `direccion` quedan en NULL y no se copian. La API los devuelve calculados del cliente al leer (hoy, de su última cita no eliminada, porque `clientes` todavía no tiene teléfono ni dirección; cuando la ficha de cliente los tenga, se leerán de ahí sin tocar `tareas`). Enviar `telefono` o `direccion` junto con un `idcliente` da 400.
| `categoria` | ENUM('general','internet','camaras') DEFAULT 'general' | igual que las recurrentes |
| `prioridad` | ENUM('baja','normal','alta') DEFAULT 'normal' | |
| `estado` | ENUM('pendiente','en_curso','hecha','cancelada') DEFAULT 'pendiente' | |
| `asignado` | TINYINT(4) NOT NULL, FK `auth.id` | mismo tipo que `auth.id` |
| `creador` | TINYINT(4) NOT NULL, FK `auth.id` | se toma de la sesión, nunca del navegador |
| `fecha_limite` | DATE NULL | sin fecha = va a "Sin fecha" |
| `hora` | TIME NULL | |
| `id_plantilla` | INT NULL, FK `tareas_programadas.id` | solo tareas generadas |
| `fecha_generada` | DATE NULL | día de la ocurrencia de la plantilla |
| `completada_en` | DATETIME NULL | se llena al pasar a `hecha` |
| `completada_por` | TINYINT(4) NULL, FK `auth.id` | |
| `creado_en`, `actualizado_en` | TIMESTAMP | |

Índices: `(asignado, estado, fecha_limite)`, `(idcliente)`, `UNIQUE (id_plantilla, fecha_generada)` para que una plantilla nunca genere dos veces el mismo día.

### Plantillas (entrega 2)

- `tareas_programadas` se mantiene tal cual y pasa a llamarse "plantillas" en la interfaz.
- Al pedir tareas (`GET /api/tareas` o `/api/mis-tareas`) el servidor genera las ocurrencias que falten desde hoy hasta hoy + 14 días con `INSERT IGNORE`, apoyándose en el índice único. No hay tareas pasadas: se generan desde el día del despliegue. *(decisión del constructor: evita un cron y es idempotente)*
- Cuando una plantilla se desactiva, se cancelan sus tareas futuras que sigan pendientes.
- La sección morada "Tareas Programadas Recurrentes" de Inicio desaparece; esas tareas pasan a verse como tareas normales.
- Se agrega editar plantilla (hoy solo hay crear y borrar). Al editarla, sus tareas futuras que sigan en `pendiente` se cancelan y se regeneran con los datos nuevos; las que estén en curso o hechas no se tocan. *(decisión del constructor: evita duplicados si cambia la fecha de inicio o la frecuencia)*
- La tarea generada copia de la plantilla: título, categoría, asignado, hora, y `cliente`/`telefono`/`direccion` (el nombre del cliente va al principio de las notas, porque la plantilla no tiene `idcliente`).

### API (todas pasan por el guardia global de `crm_security.py`)

- `GET /api/tareas?asignado=&estado=&desde=&hasta=&idcliente=` — lista para la oficina. Por defecto: no hechas ni canceladas, más las hechas de los últimos 7 días. Incluye nombre del asignado y del cliente.
- `GET /api/mis-tareas` — tareas del usuario de la sesión (pendientes, en curso y hechas hoy) **más sus citas** pendientes, ya con el usuario filtrado en el servidor (hoy el filtro se hace en el navegador).
- `POST /api/tareas` — crear. Valida título, asignado habilitado, fechas `YYYY-MM-DD`, hora `HH:MM`, enums.
- `PATCH /api/tareas/<id>` — editar campos o cambiar estado.
- `DELETE` no existe: se cancela.

### Permisos por usuario (decidido por el dueño)

Todos pueden crear y asignar tareas, pero cada permiso se puede **activar o quitar por usuario**, al estilo de la pantalla "Editar operador" de MikroWISP (interruptores agrupados por módulo).

Base genérica, pensada para que después se sumen otros módulos (Clientes, Pagos, Inventario…), aunque en esta entrega solo se usa para Tareas:

- Tabla `usuarios_permisos (idusuario TINYINT(4) FK auth.id, permiso VARCHAR(60), permitido TINYINT(1), PRIMARY KEY (idusuario, permiso))`.
- Si un usuario no tiene fila para un permiso, vale **el valor por defecto de su rol** (tabla abajo). Así, el día del despliegue nadie pierde ni gana nada sin que alguien lo cambie.
- `superadmin` siempre tiene todo y no se le puede quitar nada (evita quedarse sin acceso).
- El servidor comprueba los permisos en cada ruta; el frontend solo oculta botones. Los permisos efectivos del usuario vienen en `/api/me`.

Permisos del módulo Tareas y su valor por defecto:

| Permiso | Qué permite | admin / superadmin | moderador / usuario | tecnico |
|---|---|---|---|---|
| `tareas.acceso` | Ver el menú Tareas y las tareas de todos | Sí | Sí | No |
| `tareas.crear` | Crear tareas para sí mismo | Sí | Sí | Sí |
| `tareas.asignar` | Crear o reasignar tareas a otras personas | Sí | Sí | Sí |
| `tareas.editar_todas` | Editar o cancelar tareas de otros | Sí | Sí | No |
| `tareas.plantillas` | Crear, editar y desactivar recurrentes | Sí | No | No |

Siempre, sin permiso especial: ver *Mis tareas*, y cambiar el estado o editar las tareas propias (asignadas a uno o creadas por uno).
`invitado` y las cuentas de solo lectura no tienen ninguno, y no se pueden activar.

Pantalla: en **Configuración → Gestión de usuarios**, al editar un usuario aparece un bloque **Permisos** con una sección plegable por módulo ("Tareas · 4 de 5 activos"), un interruptor por permiso y "Seleccionar todos / Quitar todos". Solo administradores y superadmin la ven (ruta en `ADMIN_PATHS`). Cada cambio queda registrado con quién y cuándo en la misma tabla (`actualizado_por`, `actualizado_en`).

```
Permisos de JUAN (técnico)
▾ Tareas                               Activos 2 de 5
   [ ] Acceso al menú Tareas
   [x] Crear tareas
   [x] Asignar a otros
   [ ] Editar o cancelar tareas de otros
   [ ] Recurrentes
   ✓ Seleccionar todos   ✕ Quitar todos
▸ Clientes (próximamente)
```

Las rutas nuevas no se agregan a `READ_PATHS`, así que la cuenta de solo lectura no las ve. Las tareas **no** se agregan a `/api/inicio` (que sí está en `READ_PATHS`): la tarjeta de Inicio las pide a `/api/tareas` y se oculta en silencio si recibe 403. *(decisión del constructor)*

"Para quién" solo ofrece usuarios habilitados con rol `tecnico`, `usuario`, `moderador`, `administrador` o `superadmin`, excluyendo las cuentas de solo lectura; la API aplica la misma regla. *(decisión del constructor: una tarea asignada a un invitado nunca se podría terminar)*

### Pantallas

**Tareas** (`/tareas`, reemplaza el menú "Tareas" que hoy lleva a *TareasResumen*):
- Arriba: botón grande **Nueva tarea** y filtros simples: Persona · Estado · Buscar.
- Lista agrupada: Atrasadas · Hoy · Próximos días · Sin fecha · Hechas recientes. Cada fila muestra título, cliente (si hay), persona, fecha, prioridad como punto de color, y un botón de estado.
- Ventana *Nueva tarea*: Título, Para quién, Fecha (y hora opcional), Prioridad, Cliente (opcional, buscador existente `/api/clientes/buscar`, deduplicado por id), Notas. Nada más.
- Pestaña o enlace **Plantillas** para las recurrentes (solo administradores, como hoy).
- La vista actual *TareasResumen* (citas + recurrentes por rango de fechas) **se conserva** en `/tareas-programadas`, enlazada desde la pantalla Tareas como "Calendario", hasta decidir si sobra. La ruta `/tareas`, que hoy redirige a `/registros`, pasa a ser la pantalla nueva. *(decisión del constructor: no quitar algo que hoy funciona)*

Boceto:

```
Tareas                                   [+ Nueva tarea]
Persona [Todos ▾]  Estado [Abiertas ▾]  [Buscar…]

ATRASADAS (2)
 ● Revisar IP cámara bodega   · JUAN PÉREZ  · Lucas · 28/11  [Empezar]
 ● Llevar router a oficina    ·             · Mauro · 29/11  [Hecha]
HOY (3)
 ...
```

**Mis tareas** (técnico):
- Mezcla citas y tareas en Atrasadas · Hoy · Mañana · Próximas, con una etiqueta "Tarea" o "Visita".
- En cada tarea, botones grandes: **Empezar** (→ en curso), **Hecha**, y teléfono/Maps si tiene cliente.
- Las citas siguen llevando a la agenda como hoy.

**Inicio**: la tarjeta de tareas del día muestra las tareas de ese día (todas para la oficina, las suyas para el técnico) en lugar de la sección morada.

### Entregas

1. **Tareas sueltas y permisos:** tablas `tareas` y `usuarios_permisos`, API, pantalla Tareas, Mis tareas (con "Nueva tarea"), Inicio y el bloque Permisos en Gestión de usuarios. Las recurrentes siguen funcionando como hoy.
2. **Plantillas:** generación de tareas desde `tareas_programadas`, editar plantilla, quitar la sección morada.

### Pruebas y despliegue

- Hoy no hay pruebas. Se agregan pruebas de backend (pytest) para la API nueva: permisos por rol, validación, cambios de estado, generación idempotente de plantillas.
- Antes de desplegar: copia de seguridad (ya diaria) y prueba en una copia local de la base.
- Despliegue con el OK del dueño: subir backend, compilar el frontend y copiar `dist`, reiniciar `crm-backend`.

## Lo que queda a criterio del constructor

- Nombres de componentes y archivos, siguiendo `tareas_programadas*.py` y las páginas actuales.
- Reutilizar `ModalConfirm`, `authFetch`/`api`, iconos lucide y las clases CSS existentes.
- Formato de fechas: el mismo de citas (`YYYY-MM-DD`, `HH:MM`, sin zona horaria, hora local del servidor).
