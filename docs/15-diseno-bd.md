# 15. Diseño de la base de datos

El esquema de producción es PostgreSQL 14 y está definido en cuatro migraciones de `db/migrations/`. Lo aplica `compulab.infrastructure.migrations` (ADR-010) y lo usa `compulab.infrastructure.postgres_repos`. Este capítulo describe exactamente lo que hay en esos archivos.

| Migración | Contenido |
| :--- | :--- |
| `001_initial_schema.sql` | 14 tablas, claves, `CHECK`, índices e índices únicos parciales. |
| `002_overlap_constraints.sql` | Extensión `btree_gist` y dos restricciones `EXCLUDE` contra traslapes. |
| `003_closed_month_immutability.sql` | Tres funciones y cuatro disparadores que hacen inmutable un mes cerrado. |
| `004_notifications_and_payroll_student_id.sql` | Tabla `notifications` persistente (con índice `idx_notifications_recipient`) y columna `student_id` en `payroll_lines` para regenerar el CSV de Becas con el carné institucional tras reinicios. |

El runner agrega una tabla propia, `schema_migrations (version PK, name, checksum, applied_at)`. La versión de esquema actual informada por `GET /api/health/ready` en PostgreSQL es `"004"`.

## 1. Convenciones

- Las claves primarias son los identificadores de negocio (`LAB-C1`, `A-01`, `M-C1-02`), de tipo `TEXT COLLATE "C"` para que el orden sea byte a byte, igual que en SQLite. Los identificadores generados en tiempo de ejecución para turnos, reservas y marcas de asistencia usan UUID4 (`SH-<12HEX>`, `RES-<12HEX>`, `AR-<12HEX>`) y las creaciones ejecutan `INSERT` estricto (`insert(...)`, sin *upsert* ciego) para eliminar colisiones entre múltiples workers de gunicorn (ADR-003).
- Las operaciones de casos de uso que realizan múltiples escrituras (`ChangeMachineStatusUseCase`, `MarkUncoveredShiftsUseCase`, `CloseMonthUseCase`, `ManageReservationUseCase`) se ejecutan dentro de `UnitOfWork.transaction()` (ADR-012), garantizando atomicidad todo-o-nada tanto en PostgreSQL como en SQLite.
- Las fechas y horas del dominio son hora local de Costa Rica sin zona: `DATE`, `TIME` y `TIMESTAMP`. Las columnas de auditoría (`created_at`, `updated_at`, `recorded_at`) son `TIMESTAMPTZ`.
- Horas y porcentajes son `NUMERIC` sin escala fija (por ejemplo, 3,25 h); montos `NUMERIC(12,2)` o `NUMERIC(14,2)`.
- Los enumerados del dominio se guardan como `TEXT` con `CHECK (... IN (...))`.
- Las claves foráneas usan `ON DELETE RESTRICT`, salvo la disponibilidad, que se borra con su asistente (`CASCADE`).

## 2. Diagrama entidad-relación

```mermaid
erDiagram
    laboratories ||--o{ machines : tiene
    laboratories |o--o{ coordinators : "assigned_lab_id"
    laboratories ||--o{ shifts : "lab_id"
    assistants ||--o{ shifts : "assistant_id"
    assistants ||--o{ assistant_availability : declara
    laboratories ||--o{ assistant_availability : "lab_id"
    machines ||--o{ reservations : "machine_id, lab_id"
    shifts ||--o{ attendance_records : "shift_id"
    assistants ||--o{ attendance_records : "assistant_id"
    coordinators ||--o{ monthly_closures : "closed_by"
    tariff_policies ||--o{ monthly_closures : "tariff_policy_id"
    monthly_closures ||--o{ payroll_lines : "year, month"
    assistants ||--o{ payroll_lines : "assistant_id"

    laboratories {
        text lab_id PK
        text name
        text campus
        integer capacity
        bigint seq UK
    }
    coordinators {
        text coordinator_id PK
        text full_name
        text role
        text assigned_lab_id FK
        text email
    }
    assistants {
        text assistant_id PK
        text student_id
        text full_name
        text category
        numeric weekly_hours_cap
        text status
        text email
    }
    assistant_availability {
        text assistant_id PK
        smallint position PK
        text lab_id FK
        smallint weekday
        time start_time
        time end_time
    }
    shifts {
        text shift_id PK
        text lab_id FK
        text assistant_id FK
        date day_date
        time start_time
        time end_time
        text status
        boolean accepted_outside_availability
    }
    machines {
        text machine_id PK
        text lab_id FK
        text code
        text status
    }
    reservations {
        text reservation_id PK
        text student_id
        text lab_id FK
        text machine_id FK
        date day_date
        time start_time
        time end_time
        text status
        timestamp created_at
    }
    attendance_records {
        text record_id PK
        text shift_id FK
        text assistant_id FK
        text lab_id FK
        timestamp check_in
        timestamp check_out
    }
    tariff_policies {
        text policy_id PK
        date effective_from UK
        numeric rate_cat_a
        numeric rate_cat_b
        text currency
        numeric surcharge_percent
    }
    monthly_closures {
        smallint year PK
        smallint month PK
        timestamp closed_at
        text closed_by FK
        text export_reference
        numeric total_payout
        text currency
        numeric total_excess_hours
        text tariff_policy_id FK
        date tariff_effective_from
        numeric tariff_rate_cat_a
        numeric tariff_rate_cat_b
        text tariff_currency
        numeric tariff_surcharge_percent
    }
    payroll_lines {
        smallint year PK
        smallint month PK
        smallint line_no PK
        text assistant_id FK
        text assistant_name
        text category
        numeric regular_hours
        numeric surcharge_hours
        numeric unpaid_excess_hours
        numeric base_rate
        numeric surcharge_rate
        numeric total_pay
        text currency
        text student_id
    }
    notifications {
        bigint id PK
        text recipient_id
        text subject
        text body
        timestamptz created_at
    }
```

Tablas sin relaciones, que no se dibujan (además de `notifications`, que almacena los avisos persistentes filtrables por `recipient_id`): `students` (copia local del directorio para la demo: `student_id` PK, `full_name`, `email`, `active`), `auth_credentials` (`user_id` PK, `password_hash`), `app_meta` (`key` PK, `value JSONB`, `updated_at`; guarda el reloj simulado y metadatos de la demo) y `schema_migrations`.

`reservations.student_id` no tiene clave foránea a `students`: el estudiante lo valida el directorio institucional a través de `IdentityDirectoryPort`, y `students` es solo un sustituto de la demo.

## 3. Tablas

Además de las columnas del diagrama, casi todas las tablas tienen `created_at` y `updated_at` (`TIMESTAMPTZ DEFAULT now()`); `reservations.created_at` es la excepción: es `TIMESTAMP` sin zona y guarda la hora del reloj del dominio en que se hizo la reserva.

| Tabla | Clave primaria | Restricciones principales |
| :--- | :--- | :--- |
| `laboratories` | `lab_id` | `name` y `campus` no vacíos; `capacity > 0`; `seq` identidad única para conservar el orden de inserción. |
| `coordinators` | `coordinator_id` | `role IN ('SUPPORT_COORDINATOR','LAB_COORDINATOR')`; `ck_coordinators_role_lab`: el de laboratorio tiene `assigned_lab_id`, el de soporte no (mismo invariante que la entidad). FK a `laboratories`. |
| `assistants` | `assistant_id` | `category IN ('A','B')`; `weekly_hours_cap > 0`; `status IN ('ACTIVE','RESIGNED','DISMISSED')`. |
| `assistant_availability` | `(assistant_id, position)` | `weekday BETWEEN 0 AND 6`; `end_time > start_time`; `position` conserva el orden en que se declararon los bloques. |
| `shifts` | `shift_id` | `status IN ('SCHEDULED','UNCOVERED','COMPLETED')`; `end_time > start_time`; FK a laboratorio y asistente. |
| `machines` | `machine_id` | `status IN ('IN_SERVICE','OUT_OF_SERVICE')`; `uq_machines_lab_code UNIQUE (lab_id, code)`; `uq_machines_machine_lab UNIQUE (machine_id, lab_id)` como destino de la FK compuesta. |
| `reservations` | `reservation_id` | Seis estados en `CHECK`; `end_time > start_time`; `ck_reservations_max_two_hours` (`end_time - start_time <= 2 h`); `fk_reservations_machine_lab FOREIGN KEY (machine_id, lab_id) REFERENCES machines (machine_id, lab_id)`, que asegura que la máquina es de ese laboratorio. |
| `attendance_records` | `record_id` | `check_out IS NULL OR check_out > check_in`; FK a turno, asistente y laboratorio. |
| `tariff_policies` | `policy_id` | Tarifas y recargo no negativos; `uq_tariff_policies_effective_from`: dos políticas con la misma fecha de vigencia serían ambiguas. |
| `monthly_closures` | `(year, month)` | `year >= 2000`, `month BETWEEN 1 AND 12`; totales no negativos; FK a `coordinators` (`closed_by`) y `tariff_policies`; columnas `tariff_*` con la copia de la política aplicada. |
| `payroll_lines` | `(year, month, line_no)` | Horas y montos no negativos; `fk_payroll_lines_closure` a `monthly_closures`; `uq_payroll_lines_assistant UNIQUE (year, month, assistant_id)`; columna `student_id` (migración `004`) para preservar el carné institucional en el CSV de Becas. |
| `notifications` | `id` (`BIGINT GENERATED ALWAYS AS IDENTITY`) | `recipient_id` no vacío; `subject`, `body`, `created_at TIMESTAMPTZ DEFAULT now()`; índice `idx_notifications_recipient (recipient_id, id)` (migración `004`). |

## 4. Índices

Cada índice existe porque una consulta de un repositorio lo usa.

| Índice | Columnas | Consulta que atiende |
| :--- | :--- | :--- |
| `idx_coordinators_role` | `(role, coordinator_id)` | `CoordinatorRepository.list_by_role` |
| `idx_assistants_status` | `(status, assistant_id)` | `AssistantRepository.list_active` |
| `idx_shifts_lab_day` | `(lab_id, day_date, start_time)` | `ShiftRepository.list_by_lab_and_date` (apertura, CU-04, CU-09) |
| `idx_shifts_assistant_day` | `(assistant_id, day_date, start_time)` | `ShiftRepository.list_by_assistant_and_week` (traslapes y tope) |
| `idx_reservations_machine_day` | `(machine_id, day_date, start_time)` | `ReservationRepository.list_by_machine_and_date` |
| `idx_reservations_student_day` | `(student_id, day_date, start_time)` | `ReservationRepository.list_by_student` (6 h semanales) |
| `idx_reservations_active_start` | `(day_date, start_time) WHERE status = 'ACTIVE'` | `ReservationRepository.list_active_before` (barrido de ausencias) |
| `idx_attendance_check_in` | `(check_in)` | `AttendanceRepository.list_by_month` (cierre) |
| `idx_attendance_assistant_check_in` | `(assistant_id, check_in)` | `AttendanceRepository.list_by_assistant` |
| `idx_notifications_recipient` | `(recipient_id, id)` | `PostgresNotificationAdapter.list_for_recipient` (migración `004`) |

### Índices únicos parciales (reglas de negocio)

| Índice | Definición | Regla |
| :--- | :--- | :--- |
| `uq_reservations_one_occupying_per_student` | `UNIQUE (student_id) WHERE status IN ('ACTIVE','CHECKED_IN')` | RN-12: una reserva activa por estudiante (CU09-EXT-4). |
| `uq_attendance_open_per_assistant` | `UNIQUE (assistant_id) WHERE check_out IS NULL` | Un asistente no tiene dos marcas abiertas (`ATTENDANCE_ALREADY_OPEN`). |
| `uq_attendance_open_per_shift` | `UNIQUE (shift_id) WHERE check_out IS NULL` | Un turno no tiene dos marcas abiertas. |

## 5. Restricciones de exclusión (`002_overlap_constraints.sql`)

`btree_gist` permite combinar igualdad (`=`) y traslape de rangos (`&&`) en un mismo índice GiST. Desde PostgreSQL 13 es una extensión confiable, así que el dueño de la base la puede crear sin ser superusuario. Los rangos son semiabiertos (`'[)'`): 10:00–12:00 y 12:00–14:00 no chocan, igual que `TimeSlot.overlaps_with`.

```sql
ALTER TABLE shifts
    ADD CONSTRAINT ex_shifts_assistant_no_overlap
    EXCLUDE USING gist (
        assistant_id WITH =,
        tsrange(day_date + start_time, day_date + end_time, '[)') WITH &&
    )
    WHERE (status = 'SCHEDULED');

ALTER TABLE reservations
    ADD CONSTRAINT ex_reservations_machine_no_overlap
    EXCLUDE USING gist (
        machine_id WITH =,
        tsrange(day_date + start_time, day_date + end_time, '[)') WITH &&
    )
    WHERE (status IN ('ACTIVE', 'CHECKED_IN'));
```

La primera es RN-02 (CU04-EXT-3): solo cuentan turnos `SCHEDULED`, igual que en el dominio. La segunda es CU09-EXT-6: solo cuentan las reservas que ocupan la máquina. La regla de "un turno por laboratorio a la vez" (CU04-EXT-6) queda en el dominio.

## 6. Inmutabilidad de meses cerrados (`003_closed_month_immutability.sql`)

| Objeto | Qué hace |
| :--- | :--- |
| `compulab_month_is_closed(target_day DATE)` | Función `STABLE` que dice si existe un `monthly_closures` para el año y mes de esa fecha. |
| `compulab_forbid_closure_mutation()` | Lanza error con SQLSTATE `SG001`. |
| `compulab_forbid_closed_month_writes()` | Para `shifts` mira `day_date`; para `attendance_records`, `check_in::DATE`. Revisa la fila vieja y la nueva; si cualquiera cae en un mes cerrado, lanza `SG001`. |
| `trg_monthly_closures_immutable` | `BEFORE UPDATE OR DELETE` en `monthly_closures`. |
| `trg_payroll_lines_immutable` | `BEFORE UPDATE OR DELETE` en `payroll_lines`. |
| `trg_shifts_closed_month` | `BEFORE INSERT OR UPDATE OR DELETE` en `shifts`. |
| `trg_attendance_closed_month` | `BEFORE INSERT OR UPDATE OR DELETE` en `attendance_records`. |

`translate_db_error` convierte `SG001` en `MonthClosureError` (HTTP 409 `MONTH_CLOSURE_ERROR`). Insertar el cierre y sus líneas sí está permitido: es lo que hace el cierre. `TRUNCATE` no dispara triggers por fila; lo usa solo `POST /api/reset` de la demo, que se desactiva en producción.

## 7. Traducción de errores del motor

| SQLSTATE | Restricción | Excepción de dominio | HTTP |
| :--- | :--- | :--- | :--- |
| `SG001` | disparadores de mes cerrado | `MonthClosureError` | 409 |
| `23P01` | `ex_shifts_assistant_no_overlap`, `ex_reservations_machine_no_overlap` | `OverlapError` | 409 |
| `23505` | `uq_reservations_one_occupying_per_student` | `ReservationLimitError` | 409 |
| `23505` | `monthly_closures_pkey` | `MonthClosureError` | 409 |
| `23505` | `uq_attendance_open_per_*`, otras únicas | `InvariantViolationError` | 400 |
| `23503` | claves foráneas | `InvariantViolationError` | 400 |
| `23514`, `23502` | `CHECK`, `NOT NULL` | `InvariantViolationError` | 400 |

## 8. Normalización

El esquema está en tercera forma normal salvo por cuatro redundancias que dejamos a propósito:

| Redundancia | Por qué | Cómo se mantiene consistente |
| :--- | :--- | :--- |
| `reservations.lab_id` (ya se deduce de la máquina) | Las consultas por laboratorio no necesitan unir con `machines`. | FK compuesta `(machine_id, lab_id)`. |
| `attendance_records.assistant_id` y `lab_id` (ya están en el turno) | El cierre y "Mis horas" leen marcas sin unir con `shifts`. | La API exige que el turno sea del asistente al marcar entrada. No hay restricción en la base que lo impida; es un riesgo aceptado. |
| `payroll_lines.assistant_name` y `category` | Es una instantánea: si el asistente cambia de nombre o categoría, el cierre no cambia. | Inmutable por disparador. |
| `monthly_closures.tariff_*` | Copia de la política aplicada (ADR-004). | Inmutable por disparador. |

`assistant_availability` es la forma normalizada de la tupla `Assistant.availability`; `position` permite devolverla en el mismo orden.

## 9. Adaptador SQLite de desarrollo

`sqlite_repos.py` crea su propio esquema al abrir (`SqliteDatabase.init_schema`), en modo WAL y con `PRAGMA foreign_keys = ON` aplicado en cada conexión. Tiene las mismas tablas de datos (incluida la tabla `notifications`) con estas características:

- Declara restricciones reales de clave foránea (`FOREIGN KEY ... REFERENCES ...`) en `coordinators`, `shifts`, `machines`, `reservations`, `attendance_records` y `monthly_closures`, aplicadas activamente por SQLite gracias a `PRAGMA foreign_keys = ON`. No declara restricciones `EXCLUDE USING gist` ni disparadores de mes cerrado; en desarrollo esas reglas dependen del dominio y del candado por proceso.
- Soporta transacciones atómicas mediante `SqliteDatabase.transaction()` (`UnitOfWork`) y `INSERT` estricto (rechazando IDs duplicados sin *upsert* ciego).
- Fechas, horas y decimales se guardan como texto ISO; la disponibilidad de cada asistente como JSON en `assistants.availability_json`; el cierre completo como JSON en `monthly_closures.payload_json` (incluyendo `student_id` por línea).
- `reservations` tiene además `checked_in_at`.
- `shifts.accepted_outside_availability` se guarda como entero 0/1. Un archivo creado antes de que existiera la columna la recibe al abrirse (`ALTER TABLE ... ADD COLUMN ... DEFAULT 0`), igual que `email` en `coordinators` y `assistants`.
- No hay `schema_migrations`; `GET /api/health/ready` no informa versión de esquema con SQLite.

Las pruebas de `tests/test_postgres_repos.py` verifican en PostgreSQL 14 las restricciones de las secciones 4 a 6 (`IntegrityConstraintTests`), `notifications` y `INSERT` estricto (`test_notifications_and_strict_insert_duplicate_rejection`), y que la API responda igual con ambos backends (`test_api_parity_with_sqlite`). En `tests/test_platform.py`, `test_uow_transaction_insert_fks_notifications_and_payroll_student_id` verifica `UnitOfWork`, claves foráneas activas en SQLite, notificaciones persistentes y `student_id` en planilla.
