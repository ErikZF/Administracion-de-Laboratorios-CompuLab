# Contrato de la API HTTP de CompuLab

Contrato entre el backend Flask (`src/compulab/web/`) y el frontend React (`frontend/src/api/client.ts`). Los tipos TypeScript equivalentes están en [`types.ts`](types.ts) y en `frontend/src/types/api.ts`. Versión de la API: la de `compulab.__version__` (1.0.0).

## 1. Convenciones

### 1.1 Base y formato

- Todas las rutas de la API empiezan con `/api`. El mismo servidor sirve la SPA compilada en `/` (sección 5).
- Cuerpos de solicitud y respuesta en JSON UTF-8. Un cuerpo vacío se toma como `{}`. Tamaño máximo: 1 MB (si no, 413).
- Todas las respuestas JSON de `/api/*` llevan `Cache-Control: no-store`.
- Cada respuesta lleva `X-Request-ID`. Si el cliente envía uno válido (`[A-Za-z0-9._-]{1,128}`), se repite; si no, se genera.
- Los campos booleanos deben ser booleanos JSON (`true` o `false`). Cualquier otro tipo, incluidos el texto `"false"`, `0` o `null`, responde 400 `INVALID_REQUEST`; si el campo es opcional, se puede omitir.

### 1.2 Fechas, horas y números

| Tipo | Formato | Ejemplo |
| :--- | :--- | :--- |
| Fecha | `YYYY-MM-DD` | `"2026-11-02"` |
| Hora | `HH:MM`, 24 h | `"18:00"` |
| Fecha y hora con segundos | `YYYY-MM-DDTHH:MM:SS` (campo `clock`) | `"2026-11-01T08:30:00"` |
| Fecha y hora con minutos | `YYYY-MM-DDTHH:MM` (`created_at`, `check_in`, `check_out`, `closed_at`) | `"2026-11-01T08:30"` |
| Semana ISO | `[año, semana]` | `[2026, 44]` |
| Día de la semana | entero 0 (lunes) a 6 (domingo); etiqueta en `weekday_label`: `Lun`, `Mar`, `Mié`, `Jue`, `Vie`, `Sáb`, `Dom` | `0` |
| Horas y montos | número JSON (convertido desde `Decimal`); moneda `"CRC"` | `2200.0` |

Las horas son hora local de Costa Rica sin zona.

### 1.3 Enumerados

| Tipo | Valores |
| :--- | :--- |
| Categoría de asistente | `"A"`, `"B"` |
| Estado de asistente | `"ACTIVE"`, `"RESIGNED"`, `"DISMISSED"` |
| Rol de coordinador | `"SUPPORT_COORDINATOR"`, `"LAB_COORDINATOR"` |
| Estado de turno | `"SCHEDULED"`, `"UNCOVERED"`, `"COMPLETED"` |
| Estado de máquina | `"IN_SERVICE"`, `"OUT_OF_SERVICE"` |
| Estado de reserva | `"ACTIVE"`, `"CHECKED_IN"`, `"RELEASED_NO_SHOW"`, `"CANCELLED_BY_SYSTEM"`, `"CANCELLED_BY_STUDENT"`, `"COMPLETED"` |
| Rol de sesión (login) | `"student"`, `"assistant"`, `"coordinator"`, `"support"` |

### 1.4 Autenticación e identidad del actor

`POST /api/auth/login` verifica las credenciales y devuelve el rol, `persona_id`, `full_name` y un token Bearer firmado con expiración (`itsdangerous.URLSafeTimedSerializer`, `max_age=28800` s, firmado con `COMPULAB_SECRET_KEY`).

- Todos los endpoints mutadores y sensibles exigen la cabecera `Authorization: Bearer <token>` (y `GET /api/payroll/export` acepta además `?token=<token>` para descargas directas).
- Si falta el token o está mal formado, vencido o alterado, el servidor responde `401 UNAUTHORIZED`.
- Si el cuerpo de la solicitud incluye un identificador de actor (`coordinator_id`, `student_id`, `assistant_id`, `actor_id`) distinto al `persona_id` del token, el servidor rechaza la suplantación con `403 AUTHORIZATION_ERROR`.
- En `GET /api/state`, la autenticación es opcional: si se envía un token válido, `notifications[]` se filtra estrictamente a los avisos del `persona_id` autenticado; sin token, `notifications[]` se devuelve vacía. Para producción, el adaptador del directorio institucional (OIDC/LDAP) queda en diseño (ADR-006).

### 1.5 Errores

Todo error responde con:

```json
{ "error": "Mensaje legible (en inglés, para el registro)", "code": "CODIGO" }
```

El frontend muestra un texto propio en español o inglés según `code`.

| `code` | HTTP | Origen |
| :--- | :---: | :--- |
| `INVALID_REQUEST` | 400 | JSON mal formado o no es objeto, campo faltante o con formato inválido. También 405 (método no permitido) y 413 (cuerpo mayor a 1 MB). |
| `INVARIANT_VIOLATION` | 400 | `InvariantViolationError`: entidad inexistente en un caso de uso, franja inválida, turno o reserva que empieza en el pasado, reserva de más de 2 h, máquina de otro laboratorio, estudiante inactivo. Con 409 (`StateConflictError`) cuando la operación no se permite en el estado actual: marcar entrada en un turno de otro asistente o que ya no está `SCHEDULED`. También 409 cuando el cliente envía un `shift_id` o `reservation_id` que ya existe. |
| `DOMAIN_ERROR` | 400 | Cualquier `DomainError` sin entrada propia en `ERROR_MAPPING` (no ocurre con el código actual). |
| `UNAUTHORIZED` | 401 | Falta cabecera `Authorization: Bearer <token>`, formato inválido o token alterado/expirado. |
| `AUTHENTICATION_FAILED` | 401 | Identificador o contraseña incorrectos en `POST /api/auth/login`. |
| `AUTHORIZATION_ERROR` | 403 | `AuthorizationError`: suplantación de `persona_id` respecto al token Bearer, coordinador de laboratorio en otro laboratorio, cierre de mes o exportación CSV sin rol de soporte, registro de llegada de reserva o cierre administrativo por actor no autorizado, o cambio de estado de una máquina por alguien que no es el asistente de turno (o, para repararla, un coordinador de ese laboratorio). |
| `NOT_FOUND` | 404 | `NotFoundError` (máquina, asistente, turno o marca abierta que no existe) y además: ruta `/api/*` inexistente (nunca devuelve HTML), reserva inexistente, CSV no disponible, endpoint de demo desactivado. |
| `OVERLAP_ERROR` | 409 | `OverlapError`: traslape de turnos (asistente o laboratorio) o de reservas en una máquina. También la restricción de exclusión de PostgreSQL. |
| `WEEKLY_CAP_EXCEEDED` | 409 | `WeeklyCapExceededError`. |
| `AVAILABILITY_REJECTED` | 409 | `AvailabilityRejectedError`. |
| `INACTIVE_ASSISTANT` | 409 | `InactiveAssistantError`. |
| `LAB_CLOSED` | 409 | `LabClosedError`. |
| `MACHINE_UNAVAILABLE` | 409 | `MachineUnavailableError`. |
| `RESERVATION_LIMIT` | 409 | `ReservationLimitError`: segunda reserva activa o más de 6 h en la semana. |
| `MONTH_CLOSURE_ERROR` | 409 | `MonthClosureError`: CU12-EXT-1 a EXT-5, o un cambio a un mes cerrado rechazado por la base. |
| `ATTENDANCE_ALREADY_OPEN` | 409 | `AttendanceAlreadyOpenError`: el asistente ya tiene una marca abierta. |
| `ATTENDANCE_TOO_SHORT` | 409 | `AttendanceTooShortError`: la salida cae en el mismo minuto que la entrada. |
| `CLOCK_NOT_SIMULATED` | 409 | Se intentó mover el reloj en un servidor con reloj real. |
| `INTERNAL_ERROR` | 500 | Error no controlado; se registra con traza y `request_id`. |

Los códigos que corresponden a una excepción de dominio salen de `ERROR_MAPPING` en `src/compulab/web/serializers.py` (`DOMAIN_ERROR` es el valor por defecto); `INVALID_REQUEST`, `AUTHENTICATION_FAILED`, `CLOCK_NOT_SIMULATED`, `INTERNAL_ERROR` y los 404 de rutas, reservas, CSV y endpoints de demo salen de `routes.py` y `app.py`.

### 1.6 CORS

Solo para desarrollo con Vite. Orígenes permitidos: `COMPULAB_CORS_ORIGINS` (por defecto `http://localhost:5173` y `http://127.0.0.1:5173`). Métodos `GET, POST, OPTIONS`; cabecera `Content-Type`; se expone `Content-Disposition`. `OPTIONS` responde 204. En producción la SPA se sirve desde el mismo origen.

### 1.7 Avisos

Los avisos (`notifications[]`) se escriben en español, con "usted". El frontend reconoce cada uno por su asunto y lo muestra en el idioma elegido; un asunto que no reconoce se muestra tal cual.

| Asunto | Destinatario | Cuándo |
| :--- | :--- | :--- |
| `Nuevo turno asignado` | Asistente | CU-04 |
| `Reserva confirmada` | Estudiante | CU-09 |
| `Reserva liberada por no presentarse` | Estudiante | Pasaron 15 minutos sin llegada (CU-10) |
| `Reserva cancelada: equipo fuera de servicio` | Estudiante | CU-08 |
| `Turno no cubierto: <laboratorio>` | Coordinador del laboratorio y coordinador de soporte | Un turno terminó sin marca de entrada (CU-07) |
| `Reserva cancelada: turno sin asistente` | Estudiante | Su reserva pendiente quedó sin turno que la cubra (CU-07) |
| `Horas sobre el tope sin pagar (AAAA-MM)` | Coordinadores de soporte | CU-12, si hubo exceso |
| `Mes cerrado (AAAA-MM)` | Coordinadores de soporte | CU-12 |

## 2. Resumen de rutas

| Método | Ruta | Caso de uso | Éxito |
| :--- | :--- | :--- | :---: |
| GET | `/api/health` | Vivacidad | 200 |
| GET | `/api/health/ready` | Preparación | 200 / 503 |
| POST | `/api/auth/login` | CU-14 | 200 |
| GET | `/api/state` | Lectura del estado completo | 200 |
| POST | `/api/shifts/assign` | CU-04 | 201 |
| POST | `/api/reservations` | CU-09 | 201 |
| POST | `/api/reservations/release-noshows` | CU-10 | 200 |
| POST | `/api/reservations/checkin` | CU-10 | 200 |
| POST | `/api/reservations/cancel` | CU-10 | 200 |
| POST | `/api/reservations/complete` | CU-10 | 200 |
| POST | `/api/machines/toggle-status` | CU-08 | 200 |
| POST | `/api/attendance/mark` | CU-06 | 201 / 200 |
| POST | `/api/attendance/admin-close` | CU-06 (cierre administrativo) | 200 |
| POST | `/api/payroll/close` | CU-12 | 200 |
| GET | `/api/payroll/export?year=&month=` | CU-12 | 200 (CSV) |
| POST | `/api/clock/advance` | Demo | 200 |
| POST | `/api/reset` | Demo | 200 |

`/api/clock/advance` y `/api/reset` responden 404 `NOT_FOUND` si `COMPULAB_DEMO_ENDPOINTS=false` (valor por defecto en producción y `.env.example`).

## 3. Salud (`src/compulab/web/health.py`)

Ninguna de las dos toma el candado del runtime, así que responden aunque haya una solicitud larga en curso.

### GET /api/health

No toca la base de datos. Es el `HEALTHCHECK` del contenedor.

```json
{ "status": "ok", "service": "compulab", "version": "1.0.0", "environment": "production", "uptime_seconds": 512.3 }
```

### GET /api/health/ready

Ejecuta `SELECT 1`. 200 si la base responde, 503 si no.

```json
{
  "status": "ready",
  "version": "1.0.0",
  "checks": {
    "database": { "backend": "postgresql", "status": "ok", "schema_version": "004", "latency_ms": 0.84 }
  }
}
```

Con falla: `"status": "unavailable"` y en `database`, `"status": "error"` y `"error": "<clase de la excepción>"`. Con SQLite no hay `schema_version`.

## 4. API (`src/compulab/web/routes.py`)

### POST /api/auth/login

Solicitud:

```json
{ "identifier": "C-SUP", "password": "compulab123" }
```

`identifier` es el ID (`C-SUP`, `C-C1`, `A-01`, `202401001`...) o el correo institucional, sin distinguir mayúsculas. Respuesta 200 (`LoginResponse`):

```json
{
  "role": "support",
  "persona_id": "C-SUP",
  "full_name": "Sofía Vargas",
  "token": "<signed-bearer-token>"
}
```

Errores: 400 `INVALID_REQUEST` (falta un campo), 401 `AUTHENTICATION_FAILED`.

### GET /api/state

Antes de responder, aplica las reglas por tiempo, en este orden: revisa reservas `ACTIVE` con más de 15 minutos desde el inicio sin llegada (si algún turno que cubre la franja tiene marca de asistencia, las libera como `RELEASED_NO_SHOW`; si ningún turno que la cubre tuvo marca de asistencia, las cancela vía `cancel_by_system()` con `"Reserva cancelada: turno sin asistente"` y alerta a los coordinadores para no culpar al estudiante); pasa a `UNCOVERED` cada turno `SCHEDULED` que terminó sin marca de entrada, avisa al coordinador del laboratorio y al de soporte, y cancela (`CANCELLED_BY_SYSTEM`, con aviso) las reservas `ACTIVE` de ese laboratorio que se cruzaban con el turno y ya no quedan cubiertas por otro turno `SCHEDULED` o `COMPLETED`; por último completa las reservas con llegada cuya franja terminó. Un turno con marca, un turno `COMPLETED` o un turno de un mes cerrado no se toca. Respuesta 200 con todo el estado que usa el frontend:

| Campo | Contenido |
| :--- | :--- |
| `clock`, `clock_display`, `clock_date`, `clock_time`, `clock_weekday`, `clock_weekday_label`, `clock_iso_week` | Hora del sistema en varios formatos. |
| `labs[]` | `lab_id`, `name`, `campus`, `total_machines`, `in_service_count`, `out_of_service_count`, `is_open_now`, `active_shift` (turno o `null`), `occupied_machines_now`, `weekly_shift_hours`, `weekly_reserved_hours`, `weekly_occupancy_percent`. |
| `coordinators[]` | `coordinator_id`, `full_name`, `email`, `role`, `assigned_lab_id`. |
| `assistants[]` | `assistant_id`, `student_id`, `full_name`, `email`, `category`, `weekly_hours_cap`, `assigned_hours_current_week`, `status`, `availability[]` (`lab_id`, `weekday`, `weekday_label`, `start_time`, `end_time`). |
| `students[]` | `student_id`, `full_name`, `email`, `active`, `weekly_hours_used`, `weekly_hours_limit` (6.0), `has_occupying_reservation`. |
| `shifts[]` | Turno (abajo). Incluye los de los 7 días anteriores a los 14 siguientes y las fechas con turnos asignados por la API. |
| `machines[]` | `machine_id`, `lab_id`, `code`, `status`. |
| `reservations[]` | Reserva (abajo). |
| `attendance_records[]` | Marca (abajo). |
| `tariff_policy` | `policy_id`, `effective_from`, `rate_cat_a`, `rate_cat_b`, `surcharge_percent`, `currency`, o `null`. |
| `closures[]` | Cierre (abajo). |
| `notifications[]` | `index`, `recipient_id`, `subject`, `body`. Avisos persistidos en BD (`notifications`, migración `004`) y filtrados estrictamente al `persona_id` del token Bearer autenticado (lista vacía si no se envía token). |
| `metrics` | `total_labs`, `open_labs_now`, `total_machines`, `in_service_machines`, `out_of_service_machines`, `active_reservations_now`, `eligible_no_shows_now`, `weekly_reservation_hours`, `weekly_shift_hours`. |

**Turno**

```json
{
  "shift_id": "SH-101", "lab_id": "LAB-C1", "assistant_id": "A-01",
  "day_date": "2026-11-01", "weekday": 6, "weekday_label": "Dom",
  "start_time": "08:00", "end_time": "12:00", "duration_hours": 4.0,
  "status": "SCHEDULED", "qualifies_for_surcharge": true,
  "accepted_outside_availability": false, "iso_week": [2026, 44]
}
```

**Reserva**

```json
{
  "reservation_id": "RES-105", "lab_id": "LAB-C1", "machine_id": "M-C1-02", "student_id": "202401001",
  "day_date": "2026-11-01", "start_time": "09:00", "end_time": "11:00", "duration_hours": 2.0,
  "status": "ACTIVE", "created_at": "2026-11-01T08:30", "is_occupying": true, "is_no_show_now": false
}
```

**Marca de asistencia**

```json
{
  "record_id": "AR-301", "shift_id": "SH-101", "assistant_id": "A-01", "lab_id": "LAB-C1",
  "check_in": "2026-11-01T08:30", "check_out": null, "is_closed": false, "worked_hours": 0.0,
  "qualifies_for_surcharge": true, "iso_week": [2026, 44]
}
```

`qualifies_for_surcharge` de la marca sigue al turno programado (ADR-011).

**Cierre**

```json
{
  "year": 2026, "month": 10, "period": "2026-10",
  "closed_at": "2026-11-01T08:30", "closed_by": "C-SUP", "tariff_policy_id": "TP-2026-S2",
  "total_payout": 123456.0, "currency": "CRC", "total_excess_hours": 2.0,
  "export_reference": "becas://2026/10/becas_payroll_2026_10.csv",
  "filename": "becas_payroll_2026_10.csv", "csv_content": "assistant_id,...",
  "lines": [
    {
      "assistant_id": "A-01", "assistant_name": "...", "category": "A",
      "regular_hours": 10.0, "surcharge_hours": 3.0, "unpaid_excess_hours": 0.0,
      "base_rate": 2200.0, "surcharge_rate": 2750.0, "total_pay": 30250.0, "currency": "CRC"
    }
  ]
}
```

`csv_content` es `null` si el proceso que responde no generó el archivo (por ejemplo, después de reiniciar); el CSV se puede pedir siempre a `GET /api/payroll/export`.

### POST /api/shifts/assign (CU-04)

Solicitud:

```json
{
  "coordinator_id": "C-C1", "lab_id": "LAB-C1", "assistant_id": "A-01",
  "day_date": "2026-11-02", "start_time": "13:00", "end_time": "15:00",
  "assistant_accepted_override": false, "shift_id": "SH-200"
}
```

`shift_id` es opcional (si falta se genera con UUID4: `SH-<12HEX>`); la creación usa `INSERT` estricto y si ya existe un turno con ese ID responde 409 `INVARIANT_VIOLATION` sin sobrescribirlo. `assistant_accepted_override` es opcional (por defecto `false`) y debe ser un booleano JSON: con otro tipo, incluido el texto `"false"`, responde 400 `INVALID_REQUEST`. Requiere `Authorization: Bearer <token>` del coordinador (401 sin token, 403 ante suplantación). Respuesta 201: `{ "shift": Turno }`.

Errores: 400 `INVALID_REQUEST`, 400 `INVARIANT_VIOLATION` (entidad inexistente o EXT-7, turno que empieza antes de la hora actual), 403 `AUTHORIZATION_ERROR` (EXT-1), 409 `INACTIVE_ASSISTANT` (EXT-2), 409 `OVERLAP_ERROR` (EXT-3, EXT-6), 409 `WEEKLY_CAP_EXCEEDED` (EXT-4), 409 `AVAILABILITY_REJECTED` (EXT-5), 409 `MONTH_CLOSURE_ERROR` (el día cae en un mes cerrado, solo PostgreSQL).

### POST /api/reservations (CU-09)

Solicitud:

```json
{
  "student_id": "202401001", "lab_id": "LAB-C1", "machine_id": "M-C1-02",
  "day_date": "2026-11-01", "start_time": "09:00", "end_time": "11:00", "reservation_id": "RES-900"
}
```

`reservation_id` es opcional (si falta se genera con UUID4: `RES-<12HEX>`); la creación usa `INSERT` estricto y si ya existe responde 409 `INVARIANT_VIOLATION`. Requiere `Authorization: Bearer <token>` del estudiante (401 sin token, 403 ante suplantación). Antes de reservar se liberan las reservas vencidas; con reloj real se generan los turnos de cobertura del día pedido solo si `COMPULAB_DEMO_STAFF=true`. Respuesta 201: `{ "reservation": Reserva }` con estado `ACTIVE`.

Errores: 400 `INVALID_REQUEST`, 400 `INVARIANT_VIOLATION` (EXT-1 otro laboratorio, EXT-3, EXT-7, estudiante inactivo), 409 `MACHINE_UNAVAILABLE` (EXT-1), 409 `LAB_CLOSED` (EXT-2), 409 `RESERVATION_LIMIT` (EXT-4, EXT-5), 409 `OVERLAP_ERROR` (EXT-6).

### POST /api/reservations/release-noshows (CU-10)

Cuerpo vacío o `{}`. Libera las reservas `ACTIVE` con más de 15 minutos desde el inicio sin llegada y avisa a cada estudiante. Como `GET /api/state` ya hace este barrido, normalmente devuelve una lista vacía.

```json
{ "released_reservation_ids": [], "released_count": 0 }
```

### POST /api/reservations/checkin, /cancel, /complete (CU-10)

Requieren `Authorization: Bearer <token>`. Solicitud (`ReservationIdRequest`): `{ "reservation_id": "RES-105", "actor_id": "A-01" }` (`actor_id` debe coincidir con el `persona_id` del token o se responde 403 `AUTHORIZATION_ERROR`; si se omite, se usa el `persona_id` del token). Atendidos por `ManageReservationUseCase` dentro de `UnitOfWork.transaction()`. Respuesta 200: `{ "reservation": Reserva }`.

| Ruta | Transición | Autorización y rechazo |
| :--- | :--- | :--- |
| `/checkin` | `ACTIVE` a `CHECKED_IN`, desde `inicio - 15 min` hasta `inicio + 15 min` | Solo el asistente de turno de ese laboratorio o un coordinador que administre el laboratorio (403 `AUTHORIZATION_ERROR`). 409 `INVARIANT_VIOLATION` si es antes de `inicio - 15 min`, pasó la tolerancia o no está activa. |
| `/cancel` | `ACTIVE` a `CANCELLED_BY_STUDENT` | Solo el estudiante dueño de la reserva (403 `AUTHORIZATION_ERROR`). 409 `INVARIANT_VIOLATION` si no está activa. |
| `/complete` | `CHECKED_IN` a `COMPLETED` | Solo el asistente de turno de ese laboratorio o un coordinador que administre el laboratorio (403 `AUTHORIZATION_ERROR`). 409 `INVARIANT_VIOLATION` si no tiene llegada. |

Las tres: 400 `INVALID_REQUEST` sin `reservation_id`, 401 `UNAUTHORIZED` sin token válido, 404 `NOT_FOUND` si no existe.

### POST /api/machines/toggle-status (CU-08)

Solicitud: `{ "machine_id": "M-C1-02", "actor_id": "A-01" }`. Alterna entre `IN_SERVICE` y `OUT_OF_SERVICE` con `ChangeMachineStatusUseCase`. Antes aplica las reglas por tiempo de `GET /api/state`.

Quién puede hacerlo:

- Sacarla de servicio: solo el asistente de turno en el laboratorio de la máquina, es decir, con una marca abierta ahí o con un turno `SCHEDULED` ahí desde 15 minutos antes de su inicio hasta su fin.
- Repararla: ese mismo asistente, el coordinador de ese laboratorio o un coordinador de soporte.

Al pasar a fuera de servicio cancela (`CANCELLED_BY_SYSTEM`) solo las reservas pendientes de esa máquina: estado `ACTIVE` y franja sin terminar, incluidas las que están dentro de los 15 minutos de tolerancia. No toca las `CHECKED_IN`. Avisa a cada estudiante afectado. Al repararla, las listas vienen vacías.

```json
{
  "machine": { "machine_id": "M-C1-02", "lab_id": "LAB-C1", "code": "C1-PC02", "status": "OUT_OF_SERVICE" },
  "cancelled_reservation_ids": ["RES-105"],
  "notifications": [
    { "recipient_id": "202401001", "subject": "Reserva cancelada: equipo fuera de servicio", "body": "Se canceló su reserva RES-105 en el equipo C1-PC02 ..." }
  ]
}
```

Errores: 400 `INVALID_REQUEST` si falta `machine_id` o `actor_id`, 403 `AUTHORIZATION_ERROR` si el actor no está autorizado, 404 `NOT_FOUND` si la máquina no existe.

### POST /api/attendance/mark (CU-06)

Entrada:

```json
{ "assistant_id": "A-01", "shift_id": "SH-101", "action": "checkin" }
```

Salida (`shift_id` opcional; si falta se cierra la marca abierta más reciente del asistente):

```json
{ "assistant_id": "A-01", "action": "checkout" }
```

Lo atiende `RecordAttendanceUseCase` (`check_in`, `check_out`). La hora la pone el servidor. Antes de registrar se aplican las reglas por tiempo de `GET /api/state`, así que un turno que ya terminó sin marca está `UNCOVERED` y no acepta entrada. Respuestas: `checkin` 201 y `checkout` 200, ambas `{ "attendance": Marca }`.

| Error | Cuándo |
| :--- | :--- |
| 400 `INVALID_REQUEST` | Falta `assistant_id`, `action` no es `checkin` ni `checkout`, o falta `shift_id` en `checkin`. |
| 401 `UNAUTHORIZED` | Falta token Bearer válido. |
| 403 `AUTHORIZATION_ERROR` | `assistant_id` no coincide con el `persona_id` del token. |
| 404 `NOT_FOUND` | Asistente o turno inexistente; `checkout` sin marca abierta. |
| 409 `INACTIVE_ASSISTANT` | El asistente está inactivo, renunció o fue dado de baja (`RESIGNED`, `DISMISSED`). |
| 409 `INVARIANT_VIOLATION` | El turno es de otro asistente, no está `SCHEDULED` (por ejemplo, ya quedó `UNCOVERED`), o la marca de entrada se intenta fuera de la ventana `[inicio - 15 min, fin)` (`StateConflictError`). |
| 409 `ATTENDANCE_ALREADY_OPEN` | El asistente ya tiene una marca abierta. |
| 409 `ATTENDANCE_TOO_SHORT` | La salida cae en el mismo minuto que la entrada. |
| 409 `MONTH_CLOSURE_ERROR` | La marca cae en un mes cerrado. |

### POST /api/attendance/admin-close (CU-06 — cierre administrativo)

Permite a un coordinador que administre el laboratorio (o al coordinador de soporte) cerrar una marca de asistencia que quedó abierta por olvido, evitando que el cierre mensual quede bloqueado permanentemente. Requiere `Authorization: Bearer <token>`. Atendido por `RecordAttendanceUseCase.admin_close_open_record`.

Solicitud:

```json
{
  "record_id": "AR-301",
  "check_out_time": "2026-10-15T12:00",
  "reason": "Asistente olvidó marcar salida al finalizar el turno.",
  "coordinator_id": "C-SUP"
}
```

`coordinator_id` es opcional (si se envía, debe coincidir con el `persona_id` del token). Respuesta 200: `{ "attendance": Marca }`. Envía notificaciones de auditoría al asistente y a la Coordinación de Soporte.

Errores: 400 `INVALID_REQUEST` (faltan `record_id`, `check_out_time` o `reason`, o fecha inválida), 401 `UNAUTHORIZED`, 403 `AUTHORIZATION_ERROR` (actor no autorizado para ese laboratorio o suplantación), 404 `NOT_FOUND` (marca inexistente), 409 `INVARIANT_VIOLATION` (la marca ya está cerrada o `check_out_time <= check_in`), 409 `MONTH_CLOSURE_ERROR` (el mes ya está cerrado).

### POST /api/payroll/close (CU-12)

Solicitud: `{ "year": 2026, "month": 10, "coordinator_id": "C-SUP" }`. Respuesta 200:

```json
{
  "closure": Cierre,
  "export_artifact": {
    "reference": "becas://2026/10/becas_payroll_2026_10.csv",
    "filename": "becas_payroll_2026_10.csv",
    "content_type": "text/csv",
    "content": "assistant_id,assistant_name,category,regular_hours,surcharge_hours,unpaid_excess_hours,base_rate,surcharge_rate,total_pay,currency,period,student_id\n..."
  },
  "notifications": [ { "recipient_id": "C-SUP", "subject": "...", "body": "..." } ]
}
```

Antes de cerrar se aplican las reglas por tiempo de `GET /api/state`, para que los turnos del mes que terminaron sin marca queden `UNCOVERED` antes de congelarlo. `notifications` trae los avisos de ese cierre: horas sobre el tope (si las hubo) y mes cerrado, para cada coordinador de soporte.

Errores: 400 `INVALID_REQUEST` (`year` o `month` no enteros), 400 `INVARIANT_VIOLATION` (coordinador inexistente), 403 `AUTHORIZATION_ERROR` (no es de soporte, EXT-6), 409 `MONTH_CLOSURE_ERROR` (mes inválido, EXT-1 a EXT-5).

### GET /api/payroll/export?year=2026&month=10

Requiere token Bearer con rol `support` (en cabecera `Authorization: Bearer <token>` o parámetro de consulta `?token=<token>`). Respuesta 200 con el CSV: `Content-Type: text/csv; charset=utf-8` y `Content-Disposition: attachment; filename="becas_payroll_2026_10.csv"`. Columnas: `assistant_id, assistant_name, category, regular_hours, surcharge_hours, unpaid_excess_hours, base_rate, surcharge_rate, total_pay, currency, period, student_id`, una fila por asistente y una fila final `# TOTAL` con `total_pay`, `currency` y `period`. Las horas van con dos decimales como máximo (`4.33`, `0`) y las celdas de texto neutralizan inyección de fórmulas de hoja de cálculo (prefijando `'` si comienzan con `=`, `+`, `-`, `@`, `\t` o `\r`).

Si el proceso que atiende no generó el archivo (después de un reinicio, o en otro worker), lo vuelve a generar a partir del cierre guardado con el mismo puerto de exportación (`BecasFileExportPort.export_monthly_payroll`); como el cierre es inmutable y `payroll_lines.student_id` se persiste (migración `004`), el contenido es idéntico.

Errores: 400 `INVALID_REQUEST` (parámetros no enteros), 401 `UNAUTHORIZED`, 403 `AUTHORIZATION_ERROR` (rol distinto de `support`), 404 `NOT_FOUND` (mes sin cierre).

### POST /api/clock/advance (demo)

Avanza el reloj simulado:

```json
{ "minutes": 30, "hours": 0, "days": 0 }
```

o lo fija en una fecha y hora:

```json
{ "iso_datetime": "2026-11-01T11:30" }
```

Respuesta 200: `{ "clock": "2026-11-01T11:30:00", "clock_display": "2026-11-01 11:30" }`.

Errores: 400 `INVALID_REQUEST` (valores no enteros, todos en cero o fecha inválida), 409 `CLOCK_NOT_SIMULATED` (el servidor usa el reloj real; aplica a ambas formas), 404 `NOT_FOUND` (endpoints de demo desactivados).

### POST /api/reset (demo)

Vuelve la base a los datos de la demo. Respuesta 200: `{ "status": "reset", "clock": "2026-11-01T08:30:00" }`. 404 si los endpoints de demo están desactivados.

## 5. SPA y archivos estáticos

- `GET /` y cualquier ruta que no empiece con `/api/` y no sea un archivo de `frontend/dist/` devuelven `index.html` (navegación del lado del cliente).
- Los archivos de `frontend/dist/` se sirven con su tipo MIME, `ETag` y `Last-Modified`, con protección contra rutas fuera del directorio.
- Si no existe el build, `/` responde una página HTML (o JSON `{"status": "frontend_not_built"}` si el cliente pide JSON) que explica cómo compilarlo.
- En producción (`COMPULAB_ENV=production`) se agregan `Content-Security-Policy`, `Cross-Origin-Opener-Policy: same-origin` y `Permissions-Policy`. La CSP solo permite el mismo origen (`'self'`, más `data:` para imágenes): el frontend no carga fuentes, hojas de estilo ni scripts externos, y el único código en línea permitido es el script de tema de `index.html`, por su hash. En todos los ambientes: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.

## 6. Pruebas que cubren el contrato

| Prueba | Archivo | Qué cubre |
| :--- | :--- | :--- |
| `test_get_state_returns_seeded_snapshot_with_no_store_header` | `tests/test_web_api.py` | `GET /api/state`, `Cache-Control` |
| `test_cors_preflight_and_headers_for_vite_origins` | `tests/test_web_api.py` | CORS y `OPTIONS` |
| `test_unmatched_api_route_returns_json_404_never_html` | `tests/test_web_api.py` | 404 JSON |
| `test_malformed_and_non_object_json_return_400` | `tests/test_web_api.py` | `INVALID_REQUEST` |
| `test_assign_shift_success_and_error_mappings` | `tests/test_web_api.py` | CU-04 y sus códigos |
| `test_reservations_lifecycle_noshows_checkin_cancel` | `tests/test_web_api.py` | CU-09, CU-10 |
| `test_toggle_machine_status`, `test_toggle_machine_status_only_by_the_on_duty_assistant_or_a_coordinator` | `tests/test_web_api.py` | CU-08 y quién puede cambiar el estado |
| `test_assign_shift_that_starts_in_the_past_is_rejected` | `tests/test_web_api.py` | CU04-EXT-7 por HTTP |
| `test_attendance_mark_input_and_not_found_errors` | `tests/test_web_api.py` | Errores de entrada y 404 de CU-06 |
| `test_noshow_is_released_automatically_after_grace_period` | `tests/test_web_api.py` | Liberación automática en `GET /api/state` |
| `test_out_of_service_cancels_only_pending_reservations_and_notifies` | `tests/test_web_api.py` | Cancelación selectiva y `notifications` |
| `test_checkout_in_the_same_minute_returns_attendance_too_short` | `tests/test_web_api.py` | `ATTENDANCE_TOO_SHORT` |
| `test_payroll_close_and_export` | `tests/test_web_api.py` | CU-12, CSV, 403 |
| `test_payroll_export_works_after_restart_from_the_stored_closure` | `tests/test_web_api.py` | CSV regenerado desde el cierre guardado, en otra instancia |
| `test_client_supplied_ids_never_overwrite_existing_records` | `tests/test_web_api.py` | Un ID repetido responde 409 y no pisa el registro existente |
| `test_assistant_accepted_override_must_be_a_json_boolean` | `tests/test_web_api.py` | Booleanos JSON estrictos; el indicador se conserva al releer |
| `test_shift_ending_without_checkin_becomes_uncovered_and_notifies` | `tests/test_web_api.py` | Turno no cubierto en `GET /api/state`, avisos, reserva cancelada, entrada rechazada |
| `test_attendance_mark_clock_advance_and_reset` | `tests/test_web_api.py` | CU-06, reloj, reinicio |
| `test_spa_serving_with_and_without_dist_build` | `tests/test_web_api.py` | Sección 5 |
| `test_auth_login_success_and_invalid_credentials` | `tests/test_web_api.py` | Login y emisión de token Bearer |
| `test_unauthenticated_protected_endpoints_return_401`, `test_impersonation_returns_403_authorization_error` | `tests/test_web_api.py` | Autenticación Bearer obligatoria y bloqueo de suplantación |
| `test_a7_notifications_scoped_and_persist_across_restarts` | `tests/test_web_api.py` | Notificaciones filtradas por `persona_id` y persistentes |
| `test_a8_overdue_reservation_with_uncovered_shift_cancelled_not_noshow` | `tests/test_web_api.py` | Cancelación por turno sin asistente en vez de no-show |
| `test_c2_early_and_inactive_assistant_attendance_checkin_rejected`, `test_m9_admin_close_open_attendance_record` | `tests/test_web_api.py` | Ventana de check-in de asistencia, asistente inactivo y cierre administrativo |
| `test_c3_reservation_checkin_guards_and_authorization` | `tests/test_web_api.py` | Ventana `inicio - 15 min` y autorización de `/api/reservations/checkin` |
| `test_liveness`, `test_readiness_ok_and_failure` | `tests/test_platform.py` | Salud |
| `test_basic_security_headers_and_request_id`, `test_oversized_body_returns_json_413` | `tests/test_platform.py` | Cabeceras, 413 |
| `test_production_csp_cors_and_demo_endpoint_gate` | `tests/test_platform.py` | CSP, CORS configurado, endpoints de demo desactivados |
| `test_clock_can_be_set_to_exact_datetime`, `test_real_clock_rejects_clock_advance` | `tests/test_platform.py` | `iso_datetime`, `CLOCK_NOT_SIMULATED` |
| `test_api_parity_with_sqlite` | `tests/test_postgres_repos.py` | Mismas respuestas con PostgreSQL y SQLite (incluye `accepted_outside_availability` y turnos no cubiertos) |
| `test_workers_share_state_through_the_database` | `tests/test_postgres_repos.py` | Otro worker ve el cierre y descarga el CSV |
