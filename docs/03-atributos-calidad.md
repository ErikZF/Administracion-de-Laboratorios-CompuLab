# 03. Atributos de calidad

El enunciado exige tres cualidades clave: que el sistema responda siempre rápido, que tenga alta disponibilidad y que las cargas extra de matrícula y finales no lo afecten. Agregamos cuatro atributos que salen de las reglas del negocio: integridad, modificabilidad de tarifas, usabilidad en la puerta y auditabilidad.

Cada escenario sigue las seis partes del modelo del SEI (fuente, estímulo, entorno, artefacto, respuesta, medida). Al final de cada uno separamos lo que ya está implementado de lo que es diseño, y lo que medimos de lo que solo es meta.

## QA-01 Rendimiento: respuestas rápidas

| Parte | Descripción |
| :--- | :--- |
| Fuente | Estudiantes, asistentes y coordinadores desde el navegador. |
| Estímulo | Consultan el estado (`GET /api/state`), reservan (`POST /api/reservations`), marcan entrada (`POST /api/attendance/mark`) o asignan turnos. |
| Entorno | Operación normal en los cuatro laboratorios. |
| Artefacto | API Flask servida por gunicorn, casos de uso, repositorios PostgreSQL. |
| Respuesta | Cada operación hace un número pequeño y acotado de consultas indexadas (por laboratorio y día, por máquina y día, por estudiante, por asistente y semana) y valida las reglas en memoria. |
| Medida | Meta: p95 menor a 500 ms en el servidor para las operaciones anteriores. |

**Tácticas implementadas**

- Índices para cada consulta que hacen los casos de uso: `idx_shifts_lab_day`, `idx_shifts_assistant_day`, `idx_reservations_machine_day`, `idx_reservations_student_day`, índice parcial `idx_reservations_active_start` para el barrido de ausencias, `idx_attendance_check_in` para el cierre ([capítulo 15](15-diseno-bd.md)).
- `statement_timeout` de 5000 ms por conexión (`COMPULAB_DB_STATEMENT_TIMEOUT_MS`): una consulta lenta falla en vez de dejar al usuario esperando.
- `timeout = 30` s en gunicorn: un worker trabado se reemplaza.
- Frontend sin dependencias externas en tiempo de ejecución: un JS de ~114 KB comprimido (`113.77 kB` gzip) y un CSS de ~24 KB comprimido (`23.89 kB` gzip) según la compilación de Vite, servidos por el mismo contenedor. Los nombres de archivo llevan hash de contenido y Flask responde con `ETag` y `Last-Modified`, así que el navegador revalida en vez de descargar de nuevo.
- Las respuestas JSON de la API llevan `Cache-Control: no-store`. No ponemos caché de aplicación sobre datos de reservas o turnos: un dato viejo haría que el estudiante vea una máquina libre que ya no lo está.

**Qué medimos.** Con el cliente de pruebas de Flask, en proceso, SQLite y los datos de la demo, en una máquina de desarrollo de 2 núcleos: `GET /api/state` tuvo mediana de 3 ms y p95 de 4,5 ms en 50 llamadas; `POST /api/shifts/assign` (rechazado por permiso) 1,3 ms de mediana. Esto mide el código, no la red ni la concurrencia. No hicimos una prueba de carga con usuarios simultáneos; la meta de p95 < 500 ms queda pendiente de verificar en la infraestructura del TEC.

## QA-02 Disponibilidad

| Parte | Descripción |
| :--- | :--- |
| Fuente | Falla de un proceso, del contenedor de la aplicación o de la base de datos. |
| Estímulo | Un worker se cuelga, el contenedor muere o PostgreSQL se reinicia. |
| Entorno | Producción en contenedores del TEC. |
| Artefacto | Contenedores `app` y `db` de `docker-compose.yml`, gunicorn, adaptador PostgreSQL. |
| Respuesta | El servicio se recupera solo sin intervención y sin perder datos confirmados. |
| Medida | Meta: disponibilidad de 99,5 % en horario lectivo; recuperación de un worker caído en menos de 30 s. |

**Tácticas implementadas**

- **Reinicio automático:** `restart: unless-stopped` en ambos servicios. gunicorn reemplaza workers que no responden (`timeout`) y los recicla cada 5000 solicitudes (`max_requests` con `jitter` de 500) para que no se reinicien todos a la vez.
- **Salud separada en vivacidad y preparación:** `GET /api/health` no toca la base de datos y es el `HEALTHCHECK` de la imagen (cada 30 s, 3 reintentos). `GET /api/health/ready` hace `SELECT 1` y responde 503 si la base no contesta. Así una caída de PostgreSQL no provoca reinicios inútiles del contenedor de la aplicación, pero un balanceador puede sacar la instancia del tráfico.
- **Arranque ordenado:** la aplicación espera a que `db` esté sana (`depends_on: condition: service_healthy` con `pg_isready`) y el `entrypoint` reintenta la conexión hasta 60 s (`COMPULAB_DB_WAIT_SECONDS`) antes de aplicar migraciones.
- **Reconexión:** `PostgresDatabase.run` reabre la conexión una vez si se cayó (`test_reconnects_after_the_connection_is_killed`).
- **Datos durables:** volumen nombrado `pgdata`. Las migraciones solo agregan; volver a la imagen anterior no requiere bajar el esquema.
- **Apagado limpio:** `stop_grace_period: 35s` y `graceful_timeout = 30` dejan terminar las solicitudes en curso.

**Diseño, no implementado:** dos o más réplicas de `app` detrás del proxy del TEC, y respaldos programados de PostgreSQL (`pg_dump` diario). La medida de 99,5 % no se puede verificar fuera de producción.

## QA-03 Picos de carga: matrícula y finales

| Parte | Descripción |
| :--- | :--- |
| Fuente | Otros sistemas del campus saturados y más estudiantes de lo normal reservando. |
| Estímulo | Ráfagas de reservas al inicio de cada hora y consultas repetidas del estado. |
| Entorno | Semanas de matrícula y de finales. |
| Artefacto | Contenedores de CompuLab, PostgreSQL propio, gunicorn. |
| Respuesta | CompuLab no comparte recursos con los sistemas que se saturan; ante exceso de solicitudes, rechaza rápido en vez de encolar sin límite; se puede escalar agregando procesos o réplicas. |
| Medida | Meta: los tiempos de QA-01 se mantienen con el doble de solicitudes de una semana normal. Sin medición todavía. |

**Tácticas implementadas**

- **Mamparos (bulkhead):** base de datos propia en su contenedor, sin compartirla con matrícula. Límites de recursos en compose (`cpus: "1.0"`, `memory: 512M` para `app` y para `db`), para que un servicio no le quite recursos al otro ni al host.
- **Concurrencia acotada:** gunicorn con `gthread`, 2 workers y 4 hilos por defecto (`WEB_CONCURRENCY`, `GUNICORN_THREADS`) y `backlog = 256`. Cada worker tiene una conexión a la base y serializa sus solicitudes con un candado; el rendimiento crece con el número de procesos, no con los hilos. Los hilos sirven para que las sondas de salud y las descargas no esperen detrás de una solicitud larga.
- **Aplicación sin estado propio:** con PostgreSQL, todo el estado (incluido el reloj simulado de la demo) vive en la base; cada worker o réplica lo lee de ahí (`test_workers_share_state_through_the_database`). Para aguantar un pico se suben `WEB_CONCURRENCY` o el número de réplicas sin cambiar código.
- **Tiempos límite:** `statement_timeout`, `connect_timeout` de 5 s y `timeout` de gunicorn evitan que una base lenta acumule solicitudes colgadas.
- **Sin dependencia en línea de sistemas externos:** el directorio se consulta al reservar a través de `IdentityDirectoryPort`; el adaptador actual es local. El diseño para producción (capítulo 06, ADR-006) pone una caché con vencimiento y un cortacircuitos delante del directorio real.

**Limitaciones conocidas.** Con SQLite, gunicorn fuerza un solo worker. Las notificaciones ahora se persisten en SQLite y en PostgreSQL (tabla `notifications`, migración `004_notifications_and_payroll_student_id.sql`), por lo que sobreviven reinicios, se comparten entre múltiples workers de gunicorn y se filtran por `persona_id` autenticado en `GET /api/state`. No hay limitación de tasa por usuario en la aplicación; quedaría en el proxy del TEC.

## QA-04 Integridad bajo concurrencia

| Parte | Descripción |
| :--- | :--- |
| Fuente | Dos coordinadores, o dos estudiantes, al mismo tiempo. |
| Estímulo | Asignan turnos que se traslapan al mismo asistente, reservan la misma máquina o intentan modificar un mes cerrado. |
| Entorno | Varios workers o réplicas sobre la misma base PostgreSQL. |
| Artefacto | Servicios de dominio y restricciones de PostgreSQL. |
| Respuesta | El dominio rechaza la operación con un error claro. Si dos validaciones pasan a la vez, la base rechaza la segunda escritura y el adaptador la traduce al mismo error de dominio (HTTP 409). |
| Medida | Cero turnos traslapados por asistente, cero reservas traslapadas por máquina, cero estudiantes con dos reservas activas, cero cambios a meses cerrados. |

**Implementado:** restricciones `EXCLUDE USING gist` (`ex_shifts_assistant_no_overlap`, `ex_reservations_machine_no_overlap`), índices únicos parciales, disparadores de mes cerrado con SQLSTATE `SG001` y `translate_db_error` en `postgres_repos.py`. Probado contra PostgreSQL real en `IntegrityConstraintTests`.

## QA-05 Modificabilidad de tarifas

| Parte | Descripción |
| :--- | :--- |
| Fuente | Coordinación de Soporte. |
| Estímulo | Cambia la tarifa de una categoría o el porcentaje de recargo para el semestre. |
| Entorno | Sistema en producción. |
| Artefacto | `TariffPolicy` y `TariffPolicyRepository.get_effective_for`. |
| Respuesta | Se registra una nueva política con fecha de vigencia. Los cierres siguientes la usan; los cierres anteriores guardan copia de la suya. |
| Medida | Cero líneas de código cambiadas y cero redespliegues. |

**Implementado:** la política es un dato (`tariff_policies`) y el cierre la copia (`monthly_closures.tariff_*`). **Diseño:** la pantalla para registrar tarifas (CU-13); hoy se inserta la fila directamente.

## QA-06 Usabilidad en la puerta

| Parte | Descripción |
| :--- | :--- |
| Fuente | Asistente que llega al laboratorio. |
| Estímulo | Marca entrada o salida de pie, con el celular en una mano. |
| Entorno | Navegador móvil, 390 px de ancho. |
| Artefacto | `AssistantView` y `POST /api/attendance/mark`. |
| Respuesta | La pantalla muestra su turno actual y un botón grande de entrada o salida; la hora la pone el servidor. |
| Medida | Tres toques o menos y menos de 10 s hasta ver la confirmación. |

Implementado y revisado en recorridos a 390 px ([capítulo 14](14-diseno-ux-ui.md)). No hicimos pruebas con usuarios reales.

## QA-07 Auditabilidad del pago

| Parte | Descripción |
| :--- | :--- |
| Fuente | Becas o una auditoría interna. |
| Estímulo | Pregunta por qué a un asistente se le pagó cierto monto en un mes cerrado. |
| Entorno | Después del cierre. |
| Artefacto | `MonthlyClosure`, `MonthlyPayrollLine`, `AttendanceRecord`. |
| Respuesta | El cierre guarda por asistente horas regulares, con recargo y sobre el tope, tarifas aplicadas y la copia de la política. Las marcas y turnos de ese mes no se pueden modificar. |
| Medida | El monto de cualquier línea se reconstruye a partir de las marcas y la tarifa guardada. |

## Funciones de aptitud

Las cuatro corren en `scripts/check.py` antes de la suite de pruebas; si alguna falla, el script termina con código 1 y el job de CI falla. Cada una tiene una prueba negativa que le planta una violación a propósito (`tests/test_fitness.py`).

| ID | Función (`src/compulab/fitness/checks.py`) | Qué verifica | Prueba con violación plantada |
| :--- | :--- | :--- | :--- |
| FF-01 | `check_layer_dependencies` | Lista blanca estricta en `domain` (solo `compulab.domain.*` y biblioteca estándar pura); `application` no importa `infrastructure`, `web`, `fitness` ni frameworks web/BD; prohíbe imports dinámicos (`__import__`, `importlib.import_module`) en `domain`/`application`; prohíbe `infrastructure -> web`. Resuelve imports relativos. | `test_ff01_detects_layer_dependency_and_whitelist_violations` |
| FF-02 | `check_domain_purity` | En `domain` y `application` no hay imports de E/S (`os`, `sys`, `pathlib`, `io`, `socket`, `urllib`, `http`, `subprocess`, `sqlite3`, `psycopg`, `psycopg2`, `requests`, `tempfile`, `shutil`, `glob`, `logging`, `importlib`, `ctypes`, `multiprocessing`, `threading`), ni `open(...)`, ni llamadas al reloj del sistema (`datetime.now/utcnow/today`, `date.today`, `time.time/monotonic/perf_counter/...`), resolviendo alias de importación. | `test_ff02_detects_domain_purity_and_alias_violations` |
| FF-03 | `check_domain_encapsulation` | En todo `compulab/domain/`, toda asignación a `self` usa un atributo privado `self._*` (los `Enum` se excluyen) y se prohíbe `setattr(...)`. | `test_ff03_detects_public_attribute_and_setattr_across_all_domain_files` |
| FF-04 | `check_web_uses_use_cases` | Las rutas en `compulab/web/routes.py` deben invocar casos de uso de `application` y nunca llamar directamente `*_repo.save(...)`, `insert(...)` ni `delete(...)`. | `test_ff04_detects_direct_repo_writes_in_web_routes` |

`test_real_codebase_passes_all_fitness_checks` corre las cuatro sobre el código real.

| Escenario | Función de aptitud o verificación automática |
| :--- | :--- |
| QA-04 | FF-02 (las reglas no dependen de la base ni del reloj real) y `IntegrityConstraintTests` en CI contra PostgreSQL 14. |
| QA-05 | FF-01 y FF-02: la tarifa se calcula en el dominio, sin acceso a datos. |
| QA-07 | FF-03: el estado de `MonthlyClosure` y `MonthlyPayrollLine` no se puede asignar desde fuera. |
| QA-02 | Job `docker` del CI: levanta compose y exige `GET /api/health` y `GET /api/health/ready` con `"backend":"postgresql"`. |
