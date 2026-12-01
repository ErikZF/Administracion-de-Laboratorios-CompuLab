# 05. Arquitectura

## 1. Estilo

CompuLab es un monolito modular con arquitectura hexagonal (puertos y adaptadores) y DDD táctico en el núcleo. Lo elegimos por tres razones:

1. Las reglas del negocio son muchas y se cruzan (traslapes entre campus, tope de Becas, apertura derivada de turnos, recargo, semanas que cruzan de mes). Tenerlas en un dominio sin dependencias permite probarlas con dobles, como pide el enunciado.
2. Cuatro laboratorios y unos cientos de usuarios no justifican microservicios. Un solo proceso desplegable, replicable detrás de un proxy, alcanza para los atributos de calidad del capítulo 03 y evita transacciones distribuidas.
3. Las dependencias externas (base de datos, reloj, directorio, avisos, archivo de Becas) cambian entre desarrollo, pruebas y producción. Con puertos, se cambia el adaptador sin tocar las reglas.

La decisión está en el ADR-001 ([capítulo 06](06-decisiones-adr.md)). Las fronteras arquitectónicas se verifican en cada build con FF-01, FF-02, FF-03 y FF-04 ([capítulo 03](03-atributos-calidad.md)).

## 2. Contexto

```mermaid
flowchart LR
    Est["Estudiante"]
    Asis["Asistente (celular en la puerta)"]
    CLab["Coordinador de laboratorio"]
    CSop["Coordinador de soporte"]
    SG["CompuLab"]
    Dir["Directorio institucional (Centro de Cómputo)"]
    Becas["Oficina de Becas y Planilla"]

    Est -->|"reserva máquinas"| SG
    Asis -->|"marca entrada y salida, reporta máquinas"| SG
    CLab -->|"arma el horario de su laboratorio"| SG
    CSop -->|"horario de todos, cierre de mes"| SG
    SG -->|"verifica identidad"| Dir
    SG -->|"archivo CSV mensual"| Becas
```

## 3. Contenedores

```mermaid
flowchart TB
    Nav["Navegador: SPA React + TypeScript"]
    Proxy["Proxy inverso del TEC (TLS, HSTS)"]

    subgraph Host["Infraestructura de contenedores del TEC"]
        App["Contenedor app: gunicorn + Flask (compulab.web.wsgi:app), sirve la API y frontend/dist"]
        Db[("Contenedor db: PostgreSQL 14, volumen pgdata")]
    end

    Dir["Directorio institucional"]
    Becas["Oficina de Becas"]

    Nav -->|"HTTPS"| Proxy
    Proxy -->|"HTTP :8000"| App
    App -->|"psycopg 3, red interna"| Db
    App -.->|"diseño: OIDC o LDAP"| Dir
    Nav -->|"descarga CSV"| Becas
```

- **SPA.** React 19 + TypeScript 7 + Vite 8. Se compila en la primera etapa del `Dockerfile` y Flask la sirve desde el mismo contenedor, así que no hay CORS en producción.
- **API.** Flask detrás de gunicorn. Es el adaptador primario: traduce HTTP a comandos de los casos de uso, verifica tokens Bearer firmados (`itsdangerous.URLSafeTimedSerializer`) en todos los endpoints mutadores y sensibles, y traduce errores de dominio a códigos HTTP (`ERROR_MAPPING` en `serializers.py`).
- **Base de datos.** PostgreSQL 14 en su propio contenedor, sin puerto publicado. Persiste también las notificaciones (`notifications`, migración `004`) y soporta transacciones atómicas mediante `UnitOfWork`.
- **Directorio.** Hoy `StaticIdentityDirectory` (en memoria, alimentado por la semilla). El adaptador real es diseño (ADR-006).
- **Becas.** El coordinador de soporte descarga el CSV (`GET /api/payroll/export`) y lo entrega.

## 4. Capas y regla de dependencias

```mermaid
flowchart LR
    Web["compulab.web: Flask, rutas, serializadores, configuración, salud, semilla"]
    App["compulab.application: casos de uso y DTOs"]
    Dom["compulab.domain: entidades, objetos de valor, servicios, puertos, excepciones"]
    Infra["compulab.infrastructure: repositorios PostgreSQL, SQLite y memoria, migraciones, reloj, CSV, directorio, avisos persistentes"]
    Fit["compulab.fitness: FF-01, FF-02, FF-03, FF-04"]

    Web --> App
    App --> Dom
    Infra -.->|"implementa puertos"| Dom
    Web -->|"raíz de composición"| Infra
    Fit -.->|"analiza el AST"| Dom
    Fit -.->|"analiza el AST"| App
    Fit -.->|"analiza el AST"| Web
```

| Paquete | Contiene | Puede importar |
| :--- | :--- | :--- |
| `compulab.domain` | `entities.py`, `value_objects.py`, `services.py`, `ports.py`, `exceptions.py` | Lista blanca estricta: solo `compulab.domain.*` y biblioteca estándar pura (sin E/S ni imports dinámicos) |
| `compulab.application` | `use_cases.py`, `dtos.py` | `compulab.domain` (sin `infrastructure`, `web`, `fitness`, frameworks ni imports dinámicos) |
| `compulab.infrastructure` | Adaptadores de los puertos (`SqliteNotificationAdapter`, `PostgresNotificationAdapter`, `StaticIdentityDirectory`, repositorios con `UnitOfWork`, `persistence.py`, `migrations.py`) | `compulab.domain` (nunca `compulab.web`) |
| `compulab.web` | `app.py`, `routes.py`, `health.py`, `serializers.py`, `config.py`, `logging_config.py`, `auth.py`, `seed.py`, `server.py`, `wsgi.py` | Todo lo anterior (las rutas solo invocan casos de uso; FF-04 prohíbe `*_repo.save/insert/delete` en `routes.py`) |
| `compulab.fitness` | `checks.py` | Biblioteca estándar (`ast`) |

`compulab.web.seed` es la raíz de composición: instancia el `AppContainer` tipado mediante los `Protocol` de `compulab.domain.ports`, crea los repositorios y adaptadores del backend elegido (incluidos `UnitOfWork` y notificaciones persistentes) y los ocho casos de uso (`AssignShiftUseCase`, `ReserveMachineUseCase`, `ManageReservationUseCase`, `ReleaseNoShowReservationsUseCase`, `CloseMonthUseCase`, `MarkUncoveredShiftsUseCase`, `ChangeMachineStatusUseCase` y `RecordAttendanceUseCase`), inyectándolos por constructor.

### 4.1 Funciones de aptitud arquitectónica

- **FF-01 (`check_layer_dependencies`):** lista blanca estricta de módulos permitidos en `domain`, prohibición de imports dinámicos (`__import__`, `importlib.import_module`) en `domain`/`application`, prohibición de `application -> infrastructure/web/fitness` y prohibición de `infrastructure -> web`.
- **FF-02 (`check_domain_purity`):** pureza consciente de alias de importación en `domain` y `application` (prohíbe módulos de E/S, `open(...)` y llamadas directas al reloj del sistema).
- **FF-03 (`check_domain_encapsulation`):** aplica sobre todo `compulab/domain/`, exige que toda asignación a `self` sea privada (`self._*`, salvo `Enum`) y prohíbe `setattr(...)`.
- **FF-04 (`check_web_uses_use_cases`):** verifica que `compulab/web/routes.py` delegue todas las escrituras a casos de uso de `application` y nunca invoque directamente `*_repo.save`, `insert` o `delete`.

## 5. Vista de despliegue

```mermaid
flowchart TB
    subgraph Compose["docker compose (proyecto compulab)"]
        subgraph AppC["app: imagen compulab, usuario 10001, sistema de archivos de solo lectura"]
            Entry["compulab-entrypoint: migraciones y luego exec gunicorn"]
            Gun["gunicorn gthread: 2 workers x 4 hilos"]
            HC1["HEALTHCHECK: GET /api/health"]
        end
        subgraph DbC["db: postgres:14-alpine"]
            PG[("PostgreSQL 14")]
            HC2["healthcheck: pg_isready"]
        end
        Vol[("volumen pgdata")]
    end
    Env[".env (POSTGRES_PASSWORD, COMPULAB_*)"]

    Env --> AppC
    Env --> DbC
    Entry --> Gun
    Gun -->|"COMPULAB_DATABASE_URL + PGPASSWORD"| PG
    PG --> Vol
    DbC -->|"service_healthy"| AppC
```

### 5.1 Contenedor `app`

| Aspecto | Valor | Dónde |
| :--- | :--- | :--- |
| Imagen | Multietapa: `node:22-alpine` compila el frontend; `python:3.12-slim` ejecuta | `Dockerfile` |
| Usuario | `compulab`, uid/gid 10001, sin shell | `Dockerfile` |
| Arranque | `compulab-entrypoint` espera la base (`--wait 60`), aplica migraciones y hace `exec` de gunicorn para que reciba `SIGTERM` | `docker/entrypoint.sh` |
| Proceso | `gunicorn --config gunicorn.conf.py compulab.web.wsgi:app` | `Dockerfile`, `gunicorn.conf.py` |
| Salud | `HEALTHCHECK` cada 30 s contra `/api/health` (sin base de datos) | `Dockerfile` |
| Reinicio | `restart: unless-stopped` | `docker-compose.yml` |
| Recursos | 1 CPU, 512 MB | `docker-compose.yml` |
| Endurecimiento | `read_only: true` con `tmpfs` en `/tmp`, `cap_drop: ALL`, `no-new-privileges` | `docker-compose.yml` |
| Logs | JSON a stdout, rotación `json-file` de 10 MB x 3 | `logging_config.py`, `docker-compose.yml` |
| Zona horaria | `TZ=America/Costa_Rica` | `Dockerfile` |

### 5.2 Contenedor `db`

`postgres:14-alpine`, volumen nombrado `pgdata`, `healthcheck` con `pg_isready` cada 5 s, 1 CPU y 512 MB, sin puerto publicado. Solo `compose.dev.yml` lo expone en `127.0.0.1:5432` para desarrollo.

### 5.3 Configuración

Toda la configuración llega por variables de entorno y se valida al arrancar en `Settings.from_env()` (`src/compulab/web/config.py`); un valor inválido detiene el arranque con `ConfigError`. Plantilla completa en `.env.example`.

| Variable | Valor por defecto | Para qué |
| :--- | :--- | :--- |
| `COMPULAB_ENV` | `development` (`production` en la imagen) | Activa CSP y logs JSON en producción |
| `COMPULAB_DATABASE_URL` | vacío | `postgresql://...` usa PostgreSQL; vacío usa SQLite |
| `COMPULAB_SQLITE_PATH` | `data/compulab.db` | Archivo SQLite cuando no hay URL |
| `COMPULAB_SEED` | `true` | Carga los datos de la demo si la base está vacía |
| `COMPULAB_CLOCK` | `real` | `real` usa la hora del sistema; `demo`, un reloj simulado que empieza el 2026-11-01 08:30 |
| `COMPULAB_DEMO_ENDPOINTS` | `false` en producción y `.env.example` (`true` en desarrollo) | Habilita `POST /api/reset` y `POST /api/clock/advance` |
| `COMPULAB_DEMO_STAFF` | `false` | Genera turnos automáticos en modo reloj real al sembrar |
| `COMPULAB_SECRET_KEY` | clave aleatoria obligatoria en producción | Secreto para firmar y verificar tokens Bearer (`itsdangerous.URLSafeTimedSerializer`) |
| `COMPULAB_CORS_ORIGINS` | orígenes de Vite | Orígenes permitidos en desarrollo |
| `COMPULAB_LOG_LEVEL`, `COMPULAB_LOG_FORMAT` | `INFO`, `json` en producción | Logs |
| `COMPULAB_AUTO_MIGRATE`, `COMPULAB_MIGRATE_ON_START` | `true` | Migraciones al arrancar (aplicación y `entrypoint`) |
| `COMPULAB_DB_WAIT_SECONDS` | `60` | Espera de la base en el `entrypoint` |
| `COMPULAB_DB_CONNECT_TIMEOUT` | `5` | Segundos para conectar |
| `COMPULAB_DB_STATEMENT_TIMEOUT_MS` | `5000` | `statement_timeout` de cada conexión |
| `COMPULAB_TRUST_PROXY` | `false` | Acepta `X-Forwarded-*` del proxy del TEC |
| `COMPULAB_FRONTEND_DIR`, `COMPULAB_MIGRATIONS_DIR` | `frontend/dist`, `db/migrations` | Rutas |
| `WEB_CONCURRENCY`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT`, `PORT` | `2`, `4`, `30`, `8000` | gunicorn |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `compulab`, `compulab`, obligatorio | Servicio `db` |
| `COMPULAB_HTTP_PORT`, `COMPULAB_IMAGE`, `COMPULAB_VERSION` | `8000`, `compulab:local`, `1.0.0` | compose |

Para un despliegue real: `COMPULAB_SEED=false` (las cuentas de la demo comparten la contraseña `compulab123`), `COMPULAB_DEMO_ENDPOINTS=false` y `COMPULAB_TRUST_PROXY=true` detrás del proxy. HSTS lo pone el proxy del TEC.

### 5.4 Pasos de despliegue

1. `cp .env.example .env` y definir `POSTGRES_PASSWORD`.
2. `docker compose up -d --build` (o, con una imagen publicada, `COMPULAB_IMAGE=ghcr.io/<repositorio>:1.0.0 docker compose up -d --no-build`).
3. `curl http://localhost:8000/api/health/ready` debe responder `"status": "ready"` con `"backend": "postgresql"` y la versión de esquema.
4. Para volver a la versión anterior, repetir el paso 2 con la etiqueta anterior. Las migraciones solo agregan, así que el esquema nuevo es compatible.

## 6. Decisiones transversales

| Tema | Decisión | Capítulo |
| :--- | :--- | :--- |
| Persistencia | PostgreSQL 14 en producción, SQLite en desarrollo, memoria en pruebas de contrato | 06 (ADR-008), 15 |
| Concurrencia | Validación en el dominio y restricciones en la base | 06 (ADR-003) |
| Tiempo | El dominio nunca lee el reloj; recibe `now` del `ClockPort` | 06 (ADR-005), 03 (FF-02) |
| Errores | Excepciones de dominio, traducidas a JSON `{error, code}` y código HTTP en la capa web | [contrato de la API](../contracts/api-contract.md) |
| Autenticación | `POST /api/auth/login` verifica credenciales y emite un token Bearer firmado con `itsdangerous.URLSafeTimedSerializer` (vigencia 8 h). Todos los endpoints mutadores y sensibles validan `Authorization: Bearer <token>` (`401 UNAUTHORIZED` si falta o es inválido, `403 AUTHORIZATION_ERROR` ante suplantación de `persona_id`). Para producción se diseña la integración con el directorio institucional (OIDC/LDAP) | 06 (ADR-006) |
| Observabilidad | Logs JSON con `request_id` (cabecera `X-Request-ID`), registro de errores 500 con traza | 07 |
