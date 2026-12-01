# Auditoría de normalización de la base de datos y plan por etapas

Fecha: 2026-12-01 · Base: MariaDB/InnoDB, producción (293 clientes, 417 citas, 35 planes de pago, 71 cuotas)
Alcance: solo lectura. Se revisó `schema.sql` (estructura, sin datos) y cómo lo usa `backend/app.py`, `facturacion_routes.py`, `facturacion_recurrente.py`, `tareas_programadas*.py`, `tareas.py`.

> Límite de esta auditoría: no se vio ningún dato real. Cuántos clientes están duplicados y cuántas cifras de dinero tienen centavos que se perderían **no se puede saber** hasta correr las consultas de la Etapa 0 en una copia. Todo lo demás sale de la estructura y del código.

---

## 0. Resumen para el dueño (sin tecnicismos)

1. **El cliente no tiene teléfono ni domicilio propios.** Cada cita guarda su propio teléfono y domicilio. Si un cliente cambia de número, hay que cambiarlo cita por cita, y el sistema puede quedar con dos números distintos para la misma persona. Además el buscador "pega" varios números en uno (ver tabla 1, fila `citas`). Es lo más valioso de arreglar.
2. **El dinero se guarda como número "flotante"** (el tipo de dato que redondea mal) y los pagos son solo una casilla "pagado sí/no". No hay historial de cobros: no se puede registrar un abono parcial, ni corregir un cobro sin perder el rastro. Además, al editar un plan de pagos el sistema **borra todas las cuotas y las vuelve a crear** (`app.py:3321`).
3. **El "tipo" de cita es un texto con varias cosas pegadas** (`camaras-tiene-existente-instalacion`) y el código busca la palabra "soporte" dentro del texto (`app.py:3765`). Un error de tipeo o un cambio de nombre rompe reportes sin avisar.
4. Riesgo de pérdida silenciosa: **si se borra un producto se borran también, en cascada, sus renglones en las hojas de inspección** (`hojas_inspeccion_items_ibfk_2`; borrado de productos en `app.py:1633`).

Lo que **no** hay que tocar: los precios copiados en cotizaciones y hojas (son una "foto" a propósito), ver sección 4.

---

## 1. Violaciones de formas normales (solo las reales)

Nota técnica sobre 2FN: todas las tablas usan llave sustituta (`id`), así que 2FN solo se rompería por dependencias parciales sobre una llave compuesta natural. Revisadas `hojas_productos (hoja, producto)`, `citas_materiales (cita, material)` y `cotizaciones_versiones (hoja_id, version)`: cantidad y precio dependen de la llave completa. **0 violaciones de 2FN.**

| Tabla | Forma que rompe | Ejemplo concreto (columnas y código) | Riesgo real para el negocio | Prioridad |
|---|---|---|---|---|
| `citas` (`telefono`, `domicilio`) | **3FN y FNBC** (el determinante `cliente` no es llave: cliente -> teléfono, domicilio) | Se escriben al crear cada cita (`app.py:1193, 1257, 1341`) y se editan solo en esa cita (`2757`, `3147`). `clientes.telefono` y `clientes.domicilio` existen pero **ningún INSERT las llena** (`1191`, `1253`). | Mismo cliente con teléfonos distintos según la cita; cambiar un número no se refleja en las demás; el buscador concatena (`3182-3183`: `GROUP_CONCAT ... ' / '`). Al agendar sobre cliente existente, `1336` quita todo lo que no sea dígito del teléfono recibido del cliente seleccionado: si venía de esa búsqueda con 2 números, **los junta en uno inválido** (a confirmar en la copia). La detección de duplicados (`1179`, `1307`) mira solo `citas.telefono`, quitando solo espacios, guiones, paréntesis y `+` (no prefijo de país). | **Alta** |
| `citas` (`telefono` y `domicilio` juntos en la misma fila) | **4FN** (un cliente tiene un conjunto de teléfonos y un conjunto de domicilios, independientes; la fila los obliga a ir en pareja) | Un cliente con 2 teléfonos y 2 domicilios necesitaría 4 combinaciones, o se pierden datos. | Se resuelve con dos tablas separadas (teléfonos, domicilios), no una sola de "contacto". Es el diseño de la Etapa 1. | Media |
| `citas.tipo` | **1FN** (valor no atómico: 3 hechos en un texto) | `camaras-tiene-existente-instalacion`, `camaras-tiene-nuevo-soporte`, `internet`, `camarasdesdecero` (`1171`, `1256`, `1337`); el código filtra con `"soporte" in tipo_cita` y `startswith("internet")` (`3764-3768`). | Reportes y flujos dependen de subcadenas; un valor nuevo o mal escrito se cuela sin error. Mezcla servicio (internet/cámaras), cliente nuevo/existente y acción (instalación/soporte). | **Alta** |
| `citas.notas` (y `pagos_cuotas.nota`) | **1FN** (se usa como bitácora de estado) | `app.py:3053-3062` añade `[DESINSTALACIÓN POR FALTA DE PAGO - fecha]` dentro de `notas` y luego lo busca con `LIKE` para no repetirlo. Igual en `pagos_cuotas.nota` (`3074-3084`). | El hecho "desinstalada por falta de pago" no se puede consultar ni contar de forma fiable; depende de texto libre que un usuario puede editar. | Media |
| `pagos` (`cliente`) | **3FN** (`cita` ya determina `cliente`) | `pagos.cliente` y `pagos.cita`; `cita -> citas.cliente`. Se escriben los dos en `3395-3401`. Sin restricción que obligue a coincidir. | Un pago puede quedar a nombre de un cliente y colgado de la cita de otro. Al fusionar clientes (Etapa 1) hay que mover ambos. | Media |
| `cobros_recurrentes` (`cliente_id`) | **3FN** (igual: `cita_id -> cliente`) | `cliente_id` y `cita_id` ambos NOT NULL. | Mismo caso. Hoy 0 filas: es el momento más barato de decidirlo. | Baja |
| `tareas_programadas` (`cliente`, `telefono`, `direccion`) | **3FN** (teléfono y dirección dependen del cliente, no de la tarea) | Texto libre `varchar` en mayúsculas, sin `cliente_id` (`tareas_programadas_routes.py:146-148`). | La misma persona escrita de varias formas; no se puede ver "todo lo de este cliente"; si el cliente cambia de teléfono la tarea sigue con el viejo. 5 filas hoy. | Media |
| `pagos_cuotas` (`pagado`, `fechapago`, `metodo`) | **3FN** (`fechapago` está acoplada a `pagado`: no nula si y solo si pagado=1; regla impuesta solo por código, `3335-3341`); además un **valor oculto** (`pagado=2` = cancelada, `3076`) en una columna que parece sí/no | `pagado` 0/1/2 + `fechapago` + `metodo` NOT NULL aun sin pagar + `comprobante`. Un pago = columnas de la cuota. | Sin abonos parciales, sin historial, sin quién cobró. Ver Etapa 5. Es el hueco de negocio más grande aunque sea "solo" 3FN. | **Alta** |

**Conteo por forma normal:** 1FN: 2 · 2FN: 0 · 3FN: 5 · FNBC: 1 (`citas`, que también es 3FN) · 4FN: 1 (`citas`). Total: 8 hallazgos en 6 tablas.

---

## 2. Problemas de integridad que no son "forma normal" pero pesan igual

| # | Problema | Dónde | Riesgo | Prioridad |
|---|---|---|---|---|
| I1 | **Dinero como `FLOAT`** | `pagos.enganche`, `pagos.total`, `pagos_cuotas.monto`, `pagos_cuotas.interes`. Las cotizaciones y `cobros_recurrentes` ya usan `DECIMAL(12,2)`. | Centavos que "bailan" (0.1+0.2) y sumas de reportes que no cuadran (`app.py:3455-3477`). | **Alta** |
| I2 | **Precio de hoja como `INT`** | `hojas_productos.precio_final INT` mientras `productos.precio DECIMAL(6,2)` y `cotizaciones_versiones_productos.precio_final DECIMAL(12,2)`. | Un precio con centavos se redondea o trunca al guardarlo en la hoja. Además `productos.precio DECIMAL(6,2)` tiene tope 9,999.99. | **Alta** |
| I3 | `pagos.enganche_metodo INT` **sin FK** y de tipo distinto a `pagos_metodos.id TINYINT` | `schema.sql` (pagos); columna añadida por `alter_db.py:68` | Método de pago inexistente; el código ni confía en que la columna exista (`table_has_column`, `3219, 3308, 3393`). | Media |
| I4 | **Sin UNIQUE donde la lógica lo supone** | `pagos.cita` (el código lee un plan con `LIMIT 1`, `3238`); `hojas_productos (hoja, producto)` (se actualiza por esa pareja, `1687`); `citas_materiales (cita, material)` | Un duplicado hace que el sistema lea uno al azar. | Media |
| I5 | **FKs faltantes** | `clientes_sms_optin.cliente_id`, `cita_id`, `hoja_id`; `seguimiento.cliente`; `pagos.enganche_metodo` | Registros huérfanos. `clientes_sms_optin` guarda evidencia de consentimiento: no debe quedar huérfana ni borrarse en cascada. | Media |
| I6 | **Cascadas peligrosas / políticas inconsistentes** | `hojas_inspeccion_items.producto_id -> productos ON DELETE CASCADE`; `hojas_productos -> productos` sin cascada; `cotizaciones_versiones_productos` usa `SET NULL`. | Borrar un producto borra silenciosamente renglones de inspecciones; en cotizaciones no. Tres políticas distintas para lo mismo. | **Alta** (barata de corregir) |
| I7 | **Texto libre donde debería haber catálogo** | `auth.rol TINYTEXT`; `citas.tipo` y `hojas.tipo TINYTEXT`. El propio código usa valores distintos de `hojas.tipo`: con tilde (`app.py:1204`), sin tilde (`2777`) y `instalacion_confirmada` (`2292`, `2499`, un **estado** guardado en una columna de tipo). | Un filtro `tipo = 'instalacion'` se salta las filas con tilde. | Media |
| I8 | **Mezcla ENUM vs tabla de catálogo** | Catálogos en tabla: `citas_estados`, `pagos_metodos`. ENUM: `productos.categoria` (`internet/camaras/ambos`), `tareas_programadas.categoria` (`general/internet/camaras`), `postulaciones_tecnicos.estado`; la nueva `tareas` (spec) añade 3 ENUM más. La idea "internet/cámaras" tiene **3 vocabularios** (`productos.categoria`, `tareas.categoria`, `citas.tipo`). | Agregar una categoría exige `ALTER TABLE` en producción en varias tablas. Regla práctica: tabla para valores que el negocio cambia; ENUM para valores cerrados y técnicos (p. ej. `tareas.estado`). | Baja |
| I9 | **`auth.id TINYINT(4)` (con signo, tope 127)** referenciado por ~14 llaves foráneas (citas, clientes, cotizaciones, tareas, postulaciones, archivos...). Los postulantes aprobados se convierten en usuarios (`app.py:582, 4086`). | Hoy hay 12 filas. El spec de `tareas`/`usuarios_permisos` **conserva TINYINT(4)**, correcto hoy, pero suma 5 llaves más al cambio futuro. | Baja hoy, cada vez más cara de corregir. | Baja |
| I10 | **Collation mezclada** (todo es `utf8mb4` e InnoDB; 19 tablas `utf8mb4_general_ci` y 9 `utf8mb4_unicode_ci`) | `unicode_ci`: clientes_sms_optin, cobros_recurrentes, cotizaciones_versiones(+productos), facturas_recurrentes_generadas, hojas_inspeccion(+items), tareas_programadas, usuarios_archivos. El resto, `general_ci`. | Comparar texto entre tablas (p. ej. teléfono de `clientes_sms_optin` contra el de citas) puede dar "Illegal mix of collations". Ahora no falla porque se cruzan por ids. | Baja |
| I11 | **Tablas creadas desde peticiones web** | `CREATE TABLE IF NOT EXISTS` en `app.py:127` (sms_optin), `tareas_programadas` (`asegurar_tabla` en cada petición), `facturacion_recurrente.py:44`, `tareas.py:63`, `permisos.py:21`; más `table_has_column(...)` | La estructura de producción puede diferir de cualquier copia; las migraciones no quedan registradas ni se pueden revertir. | Media |
| I12 | **Tablas y columnas muertas o dudosas** | `inventario`, `materiales`, `citas_materiales`, `seguimiento` (0 filas; no se encontraron consultas sobre `inventario`, `materiales` ni `seguimiento` en `app.py`); `hojas.hojascol VARCHAR(45) DEFAULT '0'`; `hojas.descuento INT(100)` (el `(100)` no significa nada; `app.py:1204` lo trata como monto, unidad no documentada); `clientes.telefono/domicilio` sin escribir hoy (pasarán a usarse en Etapa 1). | Confusión para el siguiente desarrollador. | Baja |
| I13 | **Contraseñas legadas en texto plano toleradas** | `app.py:252-265` acepta contraseñas sin hash y las re-hashea al entrar. | Verificar que no quede ninguna fila sin hash en `auth.password`. No es normalización, pero es el mayor riesgo de seguridad de la tabla. | Media |
| I14 | Fechas como texto: **no se encontró ninguna**; todo es `DATE`/`TIME`/`DATETIME`/`TIMESTAMP`. Detalle: `pagos.fecha DATE DEFAULT current_timestamp()` es la fecha del **enganche**, no del plan (`app.py:3461`) y el nombre confunde. | | | Baja |

---

## 3. Plan por etapas

Principios de todas las etapas:
- Patrón **expandir -> migrar -> contraer**: primero se agregan estructuras nuevas sin quitar nada; el código lee de lo nuevo con respaldo en lo viejo; solo semanas después se elimina lo viejo.
- Cada etapa se prueba en una **copia** (`mysqldump` de producción restaurado en otra base, p. ej. `crm_copia`) y se despliega con respaldo previo.
- Ninguna etapa depende de la siguiente para funcionar.
- Las migraciones van en archivos SQL numerados dentro del repositorio (`migraciones/001_*.sql`) con su script de reversa, en vez de `CREATE TABLE` desde peticiones (I11).

### Etapa 0 · Diagnóstico y red de seguridad (S)

Qué cambia: nada en el esquema.

Consultas (solo `SELECT`, en la copia):

```sql
-- Teléfonos normalizados que aparecen en más de un cliente
SELECT RIGHT(REGEXP_REPLACE(c.telefono,'[^0-9]',''),10) AS tel10,
       COUNT(DISTINCT c.cliente) n, GROUP_CONCAT(DISTINCT c.cliente)
FROM citas c WHERE c.eliminado=0 GROUP BY tel10 HAVING n>1;
-- Clientes con más de un teléfono o domicilio distinto
SELECT cliente, COUNT(DISTINCT RIGHT(REGEXP_REPLACE(telefono,'[^0-9]',''),10)) tels,
       COUNT(DISTINCT domicilio) doms
FROM citas GROUP BY cliente HAVING tels>1 OR doms>1;
-- Teléfonos "pegados" (más de 13 dígitos: señal del bug de app.py:1336)
SELECT id, cliente, telefono FROM citas
WHERE LENGTH(REGEXP_REPLACE(telefono,'[^0-9]',''))>13;
-- Pagos cuyo cliente no coincide con el de su cita
SELECT p.id FROM pagos p JOIN citas c ON c.id=p.cita WHERE c.cliente<>p.cliente;
-- Centavos que se perderían al pasar FLOAT -> DECIMAL
SELECT id, monto, ROUND(monto,2) FROM pagos_cuotas WHERE ABS(monto-ROUND(monto,2))>0.001;
-- Duplicados que impedirían los UNIQUE
SELECT cita, COUNT(*) FROM pagos GROUP BY cita HAVING COUNT(*)>1;
SELECT hoja, producto, COUNT(*) FROM hojas_productos GROUP BY hoja, producto HAVING COUNT(*)>1;
-- Valores reales de tipo y rol
SELECT tipo, COUNT(*) FROM citas GROUP BY tipo;
SELECT tipo, COUNT(*) FROM hojas GROUP BY tipo;
SELECT rol, COUNT(*) FROM auth GROUP BY rol;
-- Contraseñas sin hash de werkzeug (prefijos pbkdf2: / scrypt:)
SELECT COUNT(*) FROM auth WHERE password NOT LIKE 'pbkdf2:%' AND password NOT LIKE 'scrypt:%';
```

Código: ninguno. Volver atrás: no aplica. Esfuerzo: **S**. Resultado: cifras reales que confirman o ajustan las prioridades de arriba.

### Etapa 1 · Cliente único con teléfono y domicilio (L) — la de mayor valor

La auditoría **coincide**: es lo primero.

**Qué cambia en la base**
- Se usan las columnas que ya existen, `clientes.telefono` y `clientes.domicilio`, como **principal**, más dos tablas de adicionales (4FN: separadas, no en pareja):
  - `clientes_telefonos (id, cliente_id FK, telefono VARCHAR(20) NOT NULL [solo dígitos], etiqueta VARCHAR(30) NULL, principal TINYINT(1), UNIQUE (cliente_id, telefono), INDEX (telefono))`
  - `clientes_domicilios (id, cliente_id FK, domicilio VARCHAR(255) NOT NULL, etiqueta VARCHAR(30) NULL, principal TINYINT(1), UNIQUE (cliente_id, domicilio))`
  - `citas.domicilio_id INT NULL FK` (a qué domicilio del cliente va la visita; el domicilio de **servicio** puede legítimamente cambiar entre citas: casa y negocio).
- Nueva `clientes_fusiones (id, cliente_origen, cliente_destino, fecha, usuario_id, instantanea JSON)` para auditar y deshacer.
- Se **mantiene** `citas.telefono` y `citas.domicilio` durante al menos un ciclo de despliegue. Luego (Etapa 6) `citas.domicilio` queda como foto del domicilio visitado y `citas.telefono` se retira.
- Teléfono: **no** UNIQUE global (una familia puede compartir número); el sistema avisa y pide confirmación.

**Migración de datos (con revisión humana)**
1. Normalizar a 10 dígitos (quitar `+52`, espacios, guiones) y detectar números "pegados" (más de 13 dígitos): se parten a mano.
2. Para cada cliente: teléfono principal = el de su cita no eliminada más reciente; los otros distintos pasan a `clientes_telefonos`. Igual para domicilio.
3. Detección de duplicados, generando un CSV `posibles_duplicados.csv` que **revisa una persona** (no se fusiona nada automáticamente):
   - Regla A (fuerte): mismo teléfono normalizado en dos clientes.
   - Regla B (media): mismo nombre normalizado (sin tildes, mayúsculas, sin dobles espacios) y mismo domicilio normalizado.
   - Regla C (débil): nombre muy parecido (distancia de edición hasta 2) y mismo domicilio o mismo email.
   - Columnas del CSV: id_a, id_b, nombre_a, nombre_b, teléfonos, domicilios, nº de citas, nº de pagos, regla, decisión (FUSIONAR / NO / REVISAR).
4. Fusión: solo filas marcadas FUSIONAR, en una transacción por par. Destino = el cliente con más historial. Se re-apuntan `citas`, `pagos`, `cobros_recurrentes`, `seguimiento`, `clientes_sms_optin.cliente_id` y `tareas.idcliente` al destino; los teléfonos y domicilios del origen se agregan al destino; el origen **no se borra**: se guarda en `clientes_fusiones` con su fila completa y los ids movidos, y se marca como fusionado (`fusionado_con`) para ocultarlo.
5. Comprobación posterior: ningún `pagos.cliente` distinto del `citas.cliente` de su cita.

**Código a tocar**
- `app.py`: `nuevo_registro_guardar` (1165-1195), `buscar_telefono` (1296), `nuevo_registro_camaras_*` (1253-1260, 1321-1345), editar cita/cliente (2757, 3147: ahora actualizan también `clientes`), buscar clientes (3156-3199: sin `GROUP_CONCAT`, lee de `clientes`), cobranza y listados (729-734, 766-767, 874-875, 1831, 2374, 2463, 2925).
- Corregir de paso el bug de `1336` (teléfono concatenado) leyendo el teléfono principal del cliente.
- Nuevas rutas: listar/agregar/quitar teléfonos y domicilios de un cliente; pantalla "posibles duplicados" para administradores.
- `tareas.py` (spec nueva): leerá `clientes.telefono/domicilio` en vez de la última cita; el spec ya lo prevé, sin cambios de esquema en `tareas`.
- Frontend: ficha de cliente con teléfono(s) y domicilio(s); selector de domicilio al agendar.

**Cómo probar en la copia**: restaurar el dump; ejecutar la migración; verificar que el conteo de citas, pagos y cobros por cliente se conserva tras las fusiones (suma antes = suma después); recorrer a mano: nuevo registro con teléfono existente (debe avisar), nueva cita sobre cliente existente (no pegar teléfonos), editar teléfono (se ve en todas las citas), búsqueda por teléfono viejo y nuevo.

**Cómo volver atrás**: respaldo completo antes de fusionar. Las tablas/columnas nuevas pueden quedar sin usar (el código viejo sigue funcionando porque `citas.telefono/domicilio` no se tocan). Cada fusión se revierte con `clientes_fusiones` (ids de citas/pagos movidos). Último recurso: restaurar el respaldo.

**Esfuerzo: L** (lo difícil es la revisión humana de duplicados y la pantalla de ficha, no el SQL).

### Etapa 2 · Tipos de dinero, llaves y candados (M)

Qué cambia:
- `pagos.enganche`, `pagos.total`, `pagos_cuotas.monto`, `pagos_cuotas.interes`, `hojas_productos.precio_final`, `productos.precio` pasan a `DECIMAL(12,2)`. Primero se redondea a 2 decimales y se revisa con el dueño cualquier diferencia mayor a 0.005.
- `pagos.enganche_metodo` pasa a `TINYINT(4)` con FK a `pagos_metodos`; se quita `table_has_column` (`3219, 3308, 3393`).
- `UNIQUE (cita)` en `pagos`, `UNIQUE (hoja, producto)` en `hojas_productos`, `UNIQUE (cita, material)` en `citas_materiales`, **solo si la Etapa 0 muestra cero duplicados** (si no, se resuelven a mano).
- FKs: `clientes_sms_optin(cliente_id, cita_id, hoja_id)` con `ON DELETE SET NULL` (no perder la evidencia); `seguimiento.cliente`.
- `hojas_inspeccion_items.producto_id`: cambiar `CASCADE` por `RESTRICT` (I6). Para productos usados, el borrado debe ofrecer "deshabilitar" (ya existe `habilitado`, `1553`).

Código: `app.py` 3289-3430 (usar `Decimal` en vez de `float`; reportes `3455-3577` suman `Decimal`), 1583-1633 (borrado de productos: capturar el error de FK y sugerir deshabilitar), `facturacion_routes.py`, `facturacion_recurrente.py:148-160`. Frontend: ninguno si el JSON sigue devolviendo números.

Probar en copia: totales de reportes mensuales antes y después (diferencia 0.00); intentar crear un segundo plan para una cita (debe rechazar con mensaje claro).
Volver atrás: `ALTER ... MODIFY` de regreso a FLOAT/INT y quitar índices y FKs (reversa incluida); respaldo previo.
Esfuerzo: **M**.

### Etapa 3 · Tareas programadas ligadas a cliente (S)

Qué cambia: `tareas_programadas.cliente_id INT NULL FK clientes(id) ON DELETE SET NULL`; los textos `cliente/telefono/direccion` se conservan como respaldo (5 filas).
Migración: emparejar por teléfono normalizado o nombre; lo que no empareje se revisa a mano.
Código: `tareas_programadas_routes.py:146-167` (guardar `cliente_id`; si viene, no copiar teléfono/dirección, igual que el spec de `tareas`), `tareas_programadas.py` (DDL) y la generación de tareas desde plantilla en `tareas.py` (copiar `cliente_id` a `idcliente` en vez de texto).
Depende de la Etapa 1 solo para leer el teléfono de la ficha; no es obligatoria.
Probar: crear plantilla con cliente, generar tarea, ver que muestra el teléfono vigente. Volver atrás: quitar la columna `cliente_id`. Esfuerzo: **S**.

### Etapa 4 · Tipos de cita y de hoja como columnas cerradas o catálogo (M)

Qué cambia:
- En `citas`, tres columnas cerradas: `servicio` (internet/camaras), `accion` (instalacion/soporte/...), `origen_cliente` (nuevo/existente, puede ser nulo); `citas.tipo` queda como respaldo.
- `hojas.tipo` pasa a tipo (instalacion/inspeccion) más `confirmada TINYINT(1)` (reemplaza `instalacion_confirmada`); se unifican con y sin tilde.
- `auth.rol` pasa a tabla `roles (id, codigo)` + FK, **coordinado con `usuarios_permisos`** (el spec usa el rol en texto: confirmar los valores reales, p. ej. administrador, superadmin, tecnico, usuario, moderador, invitado).
- Migración: `UPDATE` mapeando cada valor real de `citas.tipo` (lista de la Etapa 0); lo que no mapee se revisa.

Código: `app.py` 1171, 1256, 1337 (escritura), 760, 870, 2372, 3748-3768 (lectura: `accion='soporte'` en vez de buscar "soporte" en el texto), 2292 y 2499 (`confirmada=1`), 1204 y 2777 (valor único). Frontend: filtros por tipo.
Probar: cada tipo real da las mismas pantallas de soporte/instalación que antes (comparar conteos). Volver atrás: el código viejo sigue leyendo `citas.tipo`, que no se tocó. Esfuerzo: **M**.

### Etapa 5 · Libro de movimientos de pagos (L)

Qué cambia:
- Tabla nueva `pagos_movimientos` con: `id`, `pago_id` (FK), `cuota_id` (FK, puede ser nulo para el enganche), `tipo` (enganche, pago, ajuste, reverso), `monto` DECIMAL(12,2), `fecha` DATE, `metodo_id` TINYINT (FK a `pagos_metodos`), `comprobante`, `nota`, `usuario_id` TINYINT (FK a `auth`), `creado_en`. Un movimiento nunca se edita ni se borra: se corrige con un `reverso`.
- `pagos_cuotas.pagado` pasa a **derivado** (suma de movimientos >= monto + interes). Se mantiene la columna durante la transición, con una vista de saldo. `pagado=2` (cancelada) pasa a una columna `estado` (pendiente / cancelada).
- Migración: cada cuota `pagado=1` genera un movimiento (monto + interes, `fechapago`, `metodo`, `comprobante`); el enganche de cada plan genera un movimiento tipo enganche (fecha `pagos.fecha`, método `enganche_metodo`). Verificación: suma de movimientos por plan = enganche + cuotas pagadas actuales, sin diferencia.
- **Condición previa crítica**: hoy `app.py:3321` hace un borrado total de las cuotas del plan y las reinserta al editarlo. Con el libro hay que **editar las cuotas en su sitio** (UPDATE por id, INSERT para las nuevas, cancelar en vez de borrar las que ya tienen movimientos). Es el cambio de código más delicado del proyecto.

Código: `app.py` 3219-3430 (plan de pagos), 3442-3600 (reportes por `fechapago`/enganche, pasan a leer movimientos), 839 y 2925-2974 (cobranza: saldo pendiente), 3074-3085 (cancelación), `facturacion_routes.py:639-716` (marcar pagada), `facturacion_recurrente.py:148-188` (crear plan). Frontend: "Registrar abono" y detalle de movimientos.
Probar en copia: reportes de ingresos del mes iguales antes y después (por mes, método y cliente); abono parcial, reverso y saldo; correr dos veces la generación recurrente (idempotencia por `uq_factura_recurrente_periodo`).
Volver atrás: mientras `pagado` y `fechapago` se sigan escribiendo en paralelo, el código viejo funciona; la reversa es apagar la lectura del libro. Esfuerzo: **L**.

### Etapa 6 · Orden en las migraciones y limpieza (M)

- Sacar los `CREATE TABLE IF NOT EXISTS` de las peticiones (I11) a migraciones numeradas con registro en `migraciones_aplicadas`.
- Unificar collation (elegir `utf8mb4_unicode_ci` o `general_ci`) con `ALTER TABLE ... CONVERT TO` por tabla; antes comprobar que `auth.user` (UNIQUE) no colisione con la regla más estricta de `unicode_ci`.
- `pagos.cliente` / `cobros_recurrentes.cliente_id`: recomendación **dejarlos** y agregar un chequeo periódico de coincidencia (ver sección 4); quitarlos solo si el dueño prefiere 3FN estricta.
- Eliminar `hojas.hojascol`; decidir con el dueño sobre `inventario`, `materiales`, `citas_materiales`, `seguimiento` (0 filas, sin uso en el código revisado): renombrar a `_archivo_` un mes y luego eliminar.
- Retirar `citas.telefono` cuando la Etapa 1 lleve un ciclo completo en producción.

Esfuerzo: **M**. Volver atrás: respaldo + scripts de reversa.

### Etapa 7 · `auth.id` a `INT UNSIGNED` (M, opcional, última)

Toca ~14 FKs, incluidas `tareas` y `usuarios_permisos` (definidas con `TINYINT(4)` en el spec). Hacerlo de una vez, con `FOREIGN_KEY_CHECKS=0`, modificando `auth.id` y cada columna hija, y reactivar, en una ventana corta. Solo vale la pena si hay riesgo de acercarse a 127 (se ve con el `AUTO_INCREMENT` de `auth` en `information_schema.tables`). Volver atrás: respaldo. No hacerlo antes de necesitarlo.

### Orden y tamaño

| Etapa | Qué | Tamaño | Valor / riesgo |
|---|---|---|---|
| 0 | Diagnóstico y respaldo | S | Imprescindible, riesgo nulo |
| 1 | Cliente único con teléfono y domicilio (+ deduplicación) | L | Valor muy alto; riesgo medio, controlado por revisión humana |
| 2 | DECIMAL, FKs, UNIQUE, cascadas | M | Valor alto, riesgo bajo |
| 3 | Tareas programadas con `cliente_id` | S | Valor medio, riesgo bajo |
| 4 | Tipo de cita/hoja/rol como columnas cerradas o catálogo | M | Valor medio, riesgo medio (muchas pantallas leen el tipo) |
| 5 | Libro de movimientos de pagos | L | Valor alto, riesgo alto (dinero + reescribir edición de plan) |
| 6 | Migraciones ordenadas y limpieza | M | Valor medio, riesgo bajo |
| 7 | `auth.id` ampliado | M | Opcional |

La Etapa 2 es barata y reduce el riesgo de dinero antes de la Etapa 5; puede hacerse en paralelo con la Etapa 1 si hay dos personas.

### Encaje con las tablas nuevas (`tareas`, `usuarios_permisos`)

- `tareas.idcliente INT NULL FK clientes(id) ON DELETE SET NULL`: **encaja** con la Etapa 1 (la fusión actualiza `tareas.idcliente`; ya está en la lista).
- `tareas.telefono/direccion` solo cuando no hay cliente: **correcto y coherente con 3FN**; el spec ya prevé leerlos de `clientes` cuando existan (Etapa 1) sin cambiar `tareas`.
- `TINYINT(4)` en `asignado`, `creador`, `completada_por` y `usuarios_permisos.idusuario`: consistente con `auth.id` hoy; entra en la Etapa 7.
- `tareas.categoria` ENUM repite el vocabulario de `productos.categoria` y `tareas_programadas.categoria` (I8): aceptable por ser cerrado.
- `tareas.py:63` crea la tabla desde la petición (I11): mover a migración en la Etapa 6.
- `usuarios_permisos (idusuario, permiso)` con PK compuesta: sin dependencias parciales ni transitivas; cumple 3FN/FNBC. Los permisos por defecto dependen de `auth.rol` en texto libre (I7), otra razón para la Etapa 4.

---

## 4. Qué NO normalizar (y por qué)

| Qué | Por qué se queda como está |
|---|---|
| `hojas_productos.precio_final`, `cotizaciones_versiones_productos.precio_final` y `nombre_producto` | **Foto del precio al momento de cotizar.** Si el catálogo (`productos.precio`) sube, una cotización o factura ya firmada no debe cambiar. Solo corregir el tipo (INT -> DECIMAL), no la duplicación. |
| `cotizaciones_versiones.subtotal`, `descuento`, `total` | `total` se podría calcular, pero la versión debe congelar lo que vio el cliente aunque cambie la fórmula. Foto inmutable. |
| `clientes_sms_optin.nombre`, `telefono`, `consent_text`, `ip`, `user_agent` | Evidencia legal del consentimiento tal como se dio; no debe cambiar si el cliente cambia de teléfono. |
| `citas.domicilio` (como domicilio de la visita) | Foto del lugar donde se hizo el servicio; tras la Etapa 1 convive con `domicilio_id`. Lo que se retira es `citas.telefono`. |
| `pagos.cliente` y `cobros_recurrentes.cliente_id` (3FN estricta diría quitarlos) | Los reportes por cliente los usan directamente; con 35 y 0 filas el costo es irrelevante. Dejarlos y agregar un chequeo de coincidencia con la cita. Decisión del dueño. |
| `postulaciones_tecnicos.respuestas` (JSON validado) | Respuestas variables de un formulario que solo se leen completas; separarlas en tabla no tiene consulta que la aproveche. |
| `citas_preguntas` (`pregunta`, `respuesta` en texto) | La pregunta se guarda tal como se hizo ese día (si el cuestionario cambia, las citas viejas siguen mostrando lo que se preguntó). Solo se pasaría a catálogo si se quisiera reportar por pregunta. |
| `tareas.telefono/direccion` sin cliente | Contacto propio de tareas generales sin cliente real: caso permitido en el spec. |
| ENUMs cerrados (`productos.categoria`, `tareas*.categoria`, `tareas.estado`, `postulaciones_tecnicos.estado`) | Pocos valores, técnicos, que casi no cambian; una tabla de catálogo no aporta. |
| Borrado lógico (`citas.eliminado`) | Decisión de negocio (no perder historial). Recordar filtrar `eliminado=0` en toda consulta nueva: hoy no siempre se hace (p. ej. la búsqueda de clientes `3185` no lo filtra). |

---

## 5. Qué confirmar en la copia antes de empezar

1. Cuántos clientes duplicados reales hay (Etapa 0).
2. Si el bug de teléfono concatenado (`app.py:1336` + `3182`) ya dejó números inválidos en `citas.telefono`.
3. Si quedan contraseñas sin hash en `auth`.
4. Valores reales de `citas.tipo`, `hojas.tipo`, `auth.rol`.
5. Que `pagos.enganche_metodo` exista en producción (el esquema entregado sí la tiene).
