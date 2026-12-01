# 07. Componentes

Este capítulo baja un nivel desde las capas del [capítulo 05](05-arquitectura.md): qué componentes hay, qué interfaz ofrecen y de qué dependen.

## 1. Diagrama de componentes del backend

```mermaid
flowchart TB
    subgraph web["compulab.web"]
        WSGI["wsgi.py / server.py"]
        AppF["app.py: create_app, cabeceras, CORS, errores"]
        Routes["routes.py: blueprint /api"]
        Health["health.py: /api/health, /api/health/ready"]
        Ser["serializers.py: DTO JSON, ERROR_MAPPING, CompuLabRuntime"]
        Cfg["config.py: Settings.from_env"]
        Log["logging_config.py: JSON o texto"]
        Auth["auth.py: authenticate_user"]
        Seed["seed.py: raíz de composición, semilla, settle_expired_reservations"]
    end

    subgraph application["compulab.application"]
        UC04["AssignShiftUseCase"]
        UC09["ReserveMachineUseCase"]
        UCM["ManageReservationUseCase"]
        UC10["ReleaseNoShowReservationsUseCase"]
        UC07["MarkUncoveredShiftsUseCase"]
        UC08["ChangeMachineStatusUseCase"]
        UC06["RecordAttendanceUseCase"]
        UC12["CloseMonthUseCase"]
    end

    subgraph domain["compulab.domain"]
        Svc["Servicios de dominio"]
        Ent["Entidades y objetos de valor"]
        Ports["ports.py: 5 puertos externos (incl. UnitOfWork) + 9 repositorios"]
    end

    subgraph infra["compulab.infrastructure"]
        Pers["persistence.py: open_store"]
        PgR["postgres_repos.py"]
        LiteR["sqlite_repos.py"]
        MemR["in_memory_repos.py"]
        Mig["migrations.py"]
        Ext["fake_clock.py, notifications.py, exporters.py, directory.py"]
    end

    WSGI --> Cfg
    WSGI --> Log
    WSGI --> AppF
    AppF --> Routes
    AppF --> Health
    Routes --> Ser
    Routes --> Auth
    Ser --> Seed
    Seed --> Pers
    Seed --> Ext
    Routes --> UC04
    Routes --> UC09
    Routes --> UCM
    Routes --> UC12
    Routes --> UC08
    Routes --> UC06
    Seed --> UC10
    Seed --> UC07
    UC04 --> Svc
    UC07 --> Svc
    UC09 --> Svc
    UC12 --> Svc
    UCM --> Ent
    UC10 --> Ent
    UC08 --> Ent
    UC06 --> Ent
    UC04 --> Ports
    UC09 --> Ports
    UCM --> Ports
    UC10 --> Ports
    UC07 --> Ports
    UC12 --> Ports
    UC08 --> Ports
    UC06 --> Ports
    Svc --> Ent
    Pers --> PgR
    Pers --> LiteR
    Pers --> Mig
    PgR -.->|"implementa"| Ports
    LiteR -.->|"implementa"| Ports
    MemR -.->|"implementa"| Ports
    Ext -.->|"implementa"| Ports
```

## 2. Componentes y responsabilidades

### 2.1 Dominio y aplicación

| Componente | Interfaz que ofrece | Depende de |
| :--- | :--- | :--- |
| `ShiftAssignmentDomainService` | `assign_shift(coordinator, lab, assistant, slot, lab_shifts_on_day, assistant_shifts_in_week, shift_id, assistant_accepted_override) -> Shift` | Entidades |
| `MachineReservationDomainService` | `reserve_machine(reservation_id, lab, machine, student_id, slot, now, lab_shifts_on_day, machine_reservations_on_day, student_reservations) -> Reservation` | Entidades |
| `PayrollConsolidationDomainService` | `consolidate_month(year, month, assistants, attendance_records, tariff_policy, shifts_by_id, prior_week_records) -> (lines, total_payout, total_excess_hours)` | Entidades, `TariffPolicy` |
| `AssignShiftUseCase` | `execute(AssignShiftCommand) -> AssignShiftResult` | 4 repositorios, `ClockPort`, `NotificationPort` |
| `ReserveMachineUseCase` | `execute(ReserveMachineCommand) -> ReserveMachineResult` | 4 repositorios, `ClockPort`, `IdentityDirectoryPort`, `NotificationPort` |
| `ManageReservationUseCase` | `check_in(CheckInReservationCommand)`, `cancel(CancelReservationCommand)`, `complete(CompleteReservationCommand) -> ManageReservationResult` | `ReservationRepository`, `ShiftRepository`, `AttendanceRepository`, `CoordinatorRepository`, `ClockPort`, `UnitOfWork` |
| `ReleaseNoShowReservationsUseCase` | `execute() -> ReleaseNoShowResult` (verifica cobertura con marca antes de culpar al estudiante; si no hubo asistente, cancela por sistema y avisa a coordinadores) | `ReservationRepository`, `ClockPort`, `NotificationPort`; opcionales `ShiftRepository`, `AttendanceRepository`, `CoordinatorRepository`, `LaboratoryRepository` |
| `MarkUncoveredShiftsUseCase` | `execute() -> MarkUncoveredShiftsResult` (turnos pasados a `UNCOVERED` y reservas canceladas) | `ShiftRepository`, `AttendanceRepository`, `CoordinatorRepository`, `ReservationRepository`, `ClockPort`, `UnitOfWork`; opcionales `NotificationPort`, `LaboratoryRepository`, `AssistantRepository`, `MonthlyClosureRepository`; `is_slot_covered` |
| `ChangeMachineStatusUseCase` | `execute`, `mark_out_of_service`, `mark_repaired` con `ChangeMachineStatusCommand(machine_id, actor_id)` `-> ChangeMachineStatusResult` (máquina y reservas canceladas) | 6 repositorios (máquinas, reservas, turnos, marcas, asistentes, coordinadores), `ClockPort`, `UnitOfWork`; opcionales `NotificationPort`, `LaboratoryRepository` |
| `RecordAttendanceUseCase` | `check_in(CheckInCommand)`, `check_out(CheckOutCommand)`, `admin_close_open_record(AdminCloseAttendanceCommand) -> RecordAttendanceResult` | `AssistantRepository`, `ShiftRepository`, `AttendanceRepository`, `ClockPort`; opcionales `CoordinatorRepository`, `NotificationPort` |
| `CloseMonthUseCase` | `execute(CloseMonthCommand) -> CloseMonthResult` | 6 repositorios, `BecasFileExportPort`, `NotificationPort`, `ClockPort`, `UnitOfWork` |

### 2.2 Puertos y adaptadores

| Puerto (`ports.py`) | Producción | Desarrollo | Pruebas de contrato |
| :--- | :--- | :--- | :--- |
| 9 repositorios (`CoordinatorRepository` ... `MonthlyClosureRepository`) | `Postgres*Repository` | `Sqlite*Repository` | `InMemory*Repository` |
| `UnitOfWork` | `PostgresDatabase` (`transaction()`) | `SqliteDatabase` (`transaction()`) | `NoOpUnitOfWork` |
| `ClockPort` | `SystemClock`, o `PostgresClock` con `COMPULAB_CLOCK=demo` | `SqliteClock` o `SystemClock` | `FakeClock` |
| `NotificationPort` | `PostgresNotificationAdapter` (tabla `notifications`, migración `004`) | `SqliteNotificationAdapter` | `InMemoryNotificationAdapter` |
| `BecasFileExportPort` | `CsvBecasFileExporter` | `CsvBecasFileExporter` | `CsvBecasFileExporter` |
| `IdentityDirectoryPort` | `StaticIdentityDirectory` cargado por la semilla; OIDC o LDAP en diseño | `StaticIdentityDirectory` | `StaticIdentityDirectory` |

### 2.3 Infraestructura de plataforma

| Componente | Qué hace | Archivo |
| :--- | :--- | :--- |
| Selección de persistencia | `open_store(database_url, sqlite_path, **opciones)` devuelve un `PersistenceStore` con la base, los nueve repositorios y la fábrica de reloj. URL `postgresql://` o `postgres://` usa PostgreSQL (aplicando migraciones si `auto_migrate`); `sqlite:///ruta` o vacío usa SQLite; otro esquema es error. `redact_url` oculta la contraseña en los logs. | `infrastructure/persistence.py` |
| Adaptador PostgreSQL | `PostgresDatabase`: una conexión por proceso con `RLock`, `statement_timeout` y `connect_timeout`, reconexión en `run`, `ping`, `schema_version`, `init_lock` (candado consultivo para sembrar una sola vez entre workers). `translate_db_error` mapea SQLSTATE `SG001`, `23P01`, `23505`, `23503`, `23514` y `23502` a excepciones de dominio. | `infrastructure/postgres_repos.py` |
| Adaptador SQLite | `SqliteDatabase` en modo WAL con `foreign_keys = ON`; crea su esquema al abrir. | `infrastructure/sqlite_repos.py` |
| Ejecutor de migraciones | CLI `python -m compulab.infrastructure.migrations` con las órdenes `upgrade` (por defecto) y `status`, y las opciones `--wait`, `--database-url` y `--migrations-dir`. Tabla `schema_migrations`, checksum SHA-256, candado consultivo. | `infrastructure/migrations.py` |
| Configuración | `Settings` inmutable; `from_env()` valida y falla rápido con `ConfigError`; `describe()` resume sin secretos. | `web/config.py` |
| Salud | Vivacidad sin base de datos y preparación con `SELECT 1`, latencia, backend y versión de esquema. No toman el candado del runtime. | `web/health.py` |
| Logs | Un manejador a stdout; `JsonFormatter` en producción (una línea JSON por evento con `ts`, `level`, `logger`, `message` y extras). Los logs de gunicorn pasan por el mismo manejador. | `web/logging_config.py`, `gunicorn.conf.py` |
| Aplicación Flask | Cabeceras de seguridad (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`; en producción además una CSP que solo permite el mismo origen, con el hash del script en línea de `index.html`, `Cross-Origin-Opener-Policy` y `Permissions-Policy`), `X-Request-ID`, CORS solo para orígenes configurados, límite de 1 MB por cuerpo (413), errores JSON para 404, 405 y 500, bloqueo de los endpoints de demo si `COMPULAB_DEMO_ENDPOINTS=false`. | `web/app.py` |
| Runtime | `CompuLabRuntime`: contenedor de dependencias, candado por proceso, `reset()` y `sync_shared_state()` para refrescar cachés cuando la base es compartida. | `web/serializers.py` |
| Semilla y reglas por tiempo | `create_persistent_container` siembra una sola vez; `ensure_real_schedules` crea turnos de cobertura con reloj real pasando por `ShiftAssignmentDomainService`; `settle_expired_reservations` libera ausencias, pasa a `UNCOVERED` los turnos que terminaron sin marca (`MarkUncoveredShiftsUseCase`) y completa reservas terminadas. Con reloj real, `_settle_seed_history` asienta sin avisos los datos de demo que ya quedaron en el pasado. | `web/seed.py` |

## 3. Frontend

```mermaid
flowchart LR
    Main["main.tsx"] --> AppT["App.tsx: sesión, rol, tema, título dinámico, sondeo de /api/state"]
    AppT --> Top["components/Topbar.tsx"]
    AppT --> Toast["components/ToastRegion.tsx"]
    AppT --> Mod["components/Modals.tsx"]
    AppT --> Login["views/LoginView.tsx"]
    AppT --> Stu["views/StudentView.tsx (CU-09)"]
    AppT --> Asi["views/AssistantView.tsx (CU-06, CU-08, CU-10)"]
    AppT --> Coo["views/CoordinatorView.tsx (CU-04)"]
    AppT --> Sup["views/SupportView.tsx (CU-04, CU-12)"]
    Stu --> Plan["components/LabFloorplan.tsx"]
    Asi --> Plan
    AppT --> Client["api/client.ts"]
    Client -->|"JSON + Bearer /api/*"| API["API Flask"]
```

La carpeta `frontend/src/` consta exactamente de 18 archivos fuente:

| Archivo (`frontend/src/`) | Responsabilidad |
| :--- | :--- |
| `main.tsx` | Punto de entrada React (`createRoot`) y proveedor de idioma (`LanguageProvider`). |
| `App.tsx` | Shell principal: autenticación con token Bearer, enrutamiento por rol, `document.title` dinámico por vista, tema claro/oscuro y sondeo de `GET /api/state`. |
| `styles.css` | Tokens de diseño, tema claro/oscuro, estilos responsivos y foco accesible (sin dependencias externas). |
| `vite-env.d.ts` | Declaraciones de tipos de Vite para TypeScript 7 (importaciones CSS con efecto lateral). |
| `api/client.ts` | Cliente HTTP tipado por endpoint: adjunta `Authorization: Bearer <token>` y normaliza errores `{error, code}`. |
| `types/api.ts` | Contratos TypeScript de respuestas y DTOs; espejo de `contracts/types.ts`. |
| `utils/format.ts` | Formateo de fechas, horas, duraciones y montos en colones (`CRC`). |
| `i18n/LanguageContext.tsx` | Contexto React y hook `useLanguage()` para alternar ES/EN. |
| `i18n/translations.ts` | Diccionario tipado ES (tratamiento formal «usted») / EN. |
| `components/Topbar.tsx` | Barra superior con identidad del usuario, cambio de idioma/tema y cierre de sesión. |
| `components/ToastRegion.tsx` | Región `aria-live` para avisos transitorios y errores. |
| `components/Modals.tsx` | Diálogos nativos accesibles, incluido el modal de confirmación irreversible de cierre mensual. |
| `components/LabFloorplan.tsx` | Plano interactivo de estaciones del laboratorio con leyenda de estado y selección de equipo. |
| `views/LoginView.tsx` | Inicio de sesión por correo o carné/ID institucional (`POST /api/auth/login`). |
| `views/StudentView.tsx` | Flujo de reserva de equipo (CU-09), consulta de horas semanales y cancelación. |
| `views/AssistantView.tsx` | Marcado de entrada/salida (CU-06), registro de llegadas (CU-10) y reporte de equipos fuera de servicio (CU-08). |
| `views/CoordinatorView.tsx` | Calendario semanal de 7 días (`07:00–21:00`, incluidos sábado y domingo) y asignación de turnos (CU-04) con navegación por teclado WAI-ARIA en pestañas. |
| `views/SupportView.tsx` | Supervisión global de laboratorios, tarjeta de política tarifaria vigente, vista previa de pago estimado, cierre mensual con confirmación (CU-12) y descarga del CSV de Becas. |

## 4. Pipeline de CI/CD

```mermaid
flowchart LR
    Push["push a main o pull request"] --> CI

    subgraph CI["ci.yml"]
        B["backend: Python 3.11 y 3.12, ruff, scripts/check.py"]
        P["postgres-integration: PostgreSQL 14, migraciones x2, tests.test_postgres_repos sin saltos"]
        F["frontend: Node 22, npm ci, tsc, build, artefacto dist"]
        D["docker: build con caché, compose up --wait, health y ready"]
    end

    Main["CI terminó en verde para un push a main, o etiqueta vX.Y.Z"] --> R

    subgraph R["release.yml"]
        G["etiqueta: exige un CI verde sobre ese commit"]
        V["versión = compulab.__version__, la etiqueta debe coincidir"]
        I["build del commit probado y push a GHCR: sha-corto, latest, semver, SBOM, procedencia"]
        GR["GitHub Release (solo etiquetas)"]
        G --> V --> I --> GR
    end

    I --> Reg[("ghcr.io")]
    Reg -->|"docker pull manual"| TEC["Infraestructura de contenedores del TEC"]
    Manual["workflow_dispatch"] --> Run["deploy-instructions: órdenes de despliegue en el resumen del job"]
```

Los cuatro jobs de `ci.yml` corren en paralelo y cualquiera que falle marca el commit en rojo. `release.yml` no corre con el push a `main`: espera a que CI termine en verde (`workflow_run`) y construye exactamente el commit que CI probó; con una etiqueta, primero verifica que CI pasó en ese commit, así que una imagen que no pasó las pruebas nunca se publica. El paso de `scripts/check.py` ejecuta primero las funciones de aptitud y luego toda la suite; una violación de capas detiene el build.
