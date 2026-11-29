# 06. Decisiones de arquitectura (ADR)

Cada ADR tiene contexto, decisión, alternativas y consecuencias. Todas están aceptadas. Las referencias a QA, R y RN apuntan a los capítulos 01 y 03.

| ID | Decisión | Relacionado con |
| :--- | :--- | :--- |
| ADR-001 | Monolito modular con arquitectura hexagonal y DDD táctico | QA-04, QA-05, FF-01..03 |
| ADR-002 | Python + Flask en el backend, React + TypeScript en el frontend | R-03 |
| ADR-003 | Doble defensa contra traslapes: dominio y restricciones de la base | QA-04, RN-01, RN-02, RN-12 |
| ADR-004 | Tarifa como dato con vigencia y cierre de mes inmutable | QA-05, QA-07, RN-17 |
| ADR-005 | Dependencias externas como `Protocol` en `compulab.domain.ports` | FF-01, FF-02 |
| ADR-006 | Aislamiento frente a picos y frente al directorio | QA-02, QA-03 |
| ADR-007 | Contenedores, Docker Compose y gunicorn en producción | R-01, QA-02, QA-03 |
| ADR-008 | PostgreSQL 14 en producción, SQLite solo en desarrollo y pruebas | R-02, QA-04 |
| ADR-009 | CI/CD con GitHub Actions y publicación de imágenes en GHCR | R-03 |
| ADR-010 | Migraciones versionadas en archivos SQL | R-02, QA-02 |
| ADR-011 | Reglas de planilla: recargo por inicio del turno y tope en semanas que cruzan de mes | RN-15, RN-16 |

---

## ADR-001 Monolito modular con arquitectura hexagonal y DDD táctico

**Contexto.** Las reglas del sistema se cruzan entre sí y cambian poco; las dependencias externas (base, reloj, directorio, Becas) cambian entre ambientes. El enunciado pide clases de dominio con invariantes en el constructor, atributos privados, dependencias externas como interfaces inyectadas y pruebas con dobles.

**Decisión.** Un solo desplegable con paquetes `domain`, `application`, `infrastructure`, `web` y `fitness`. Las entidades y objetos de valor validan en el constructor y guardan su estado en atributos `_privados`. Los servicios de dominio resuelven reglas que involucran varias entidades. Los casos de uso orquestan repositorios y puertos.

**Alternativas.**
- Microservicios (turnos, reservas, planilla). Descartado: la regla de apertura une turnos y reservas, y la planilla necesita turnos y marcas; separarlos obliga a consistencia eventual en reglas que deben ser inmediatas.
- MVC con modelos del ORM. Descartado: las reglas terminan repartidas entre controladores y consultas, y no se pueden probar sin base de datos.

**Consecuencias.** Las pruebas de contrato corren en milisegundos con repositorios en memoria. A cambio, mantenemos el mapeo entre entidades y filas en cada adaptador de persistencia (tres implementaciones de nueve repositorios).

---

## ADR-002 Python + Flask en el backend, React + TypeScript en el frontend

**Contexto.** Todo debe ser código abierto (R-03). El equipo conoce Python y React. Las funciones de aptitud necesitan analizar el código fuente.

**Decisión.** Python 3.12 con Flask 3 y la biblioteca estándar para pruebas (`unittest`) y análisis (`ast`). Frontend con React 19, TypeScript 5.7 y Vite 6, sin bibliotecas de componentes.

**Alternativas.**
- Java con Spring Boot. Viable y libre, pero más pesado para el tamaño del proyecto y el tiempo disponible.
- Django. Trae un ORM y un modelo de aplicación que empujan hacia modelos anémicos; Flask nos deja la capa web delgada.

**Consecuencias.** Pocas dependencias (tres en tiempo de ejecución). Python no obliga tipos, así que usamos anotaciones, validación en constructores y FF-03. Sin bibliotecas de UI, la accesibilidad la construimos nosotros (capítulo 14).

---

## ADR-003 Doble defensa contra traslapes

**Contexto.** Dos coordinadores pueden asignar a la vez turnos traslapados al mismo asistente, o dos estudiantes reservar la misma máquina. Si cada solicitud lee, valida y escribe por separado, las dos pasan la validación (condición de carrera entre la verificación y la escritura). Con varios workers o réplicas, un candado en memoria no alcanza.

**Decisión.**
1. Las reglas completas se validan en el dominio (`ShiftAssignmentDomainService`, `MachineReservationDomainService`), con errores claros.
2. En PostgreSQL, las reglas que se pueden expresar como restricciones también están en la base: `ex_shifts_assistant_no_overlap` y `ex_reservations_machine_no_overlap` (`EXCLUDE USING gist` con `btree_gist`), `uq_reservations_one_occupying_per_student` (índice único parcial) y `ck_reservations_max_two_hours`. `translate_db_error` convierte la violación en la misma excepción de dominio, que la API responde con 409.
3. Dentro de un proceso, las solicitudes que modifican estado se serializan con un candado del runtime.

**Alternativas.**
- Aislamiento `SERIALIZABLE` en todas las transacciones. Descartado como único mecanismo: más reintentos que manejar y no documenta la regla en el esquema.
- Candados en un servicio externo (Redis). Descartado: otro contenedor que operar, y si el candado vence se puede guardar un traslape.

**Consecuencias.** Las reglas de traslape quedan escritas dos veces (Python y SQL); las pruebas `IntegrityConstraintTests` verifican que la base las aplica. El tope semanal de Becas y la apertura del laboratorio no se pueden expresar como restricción simple, así que dependen del dominio y del candado por proceso; con varias réplicas, dos asignaciones simultáneas al mismo asistente en turnos distintos podrían sumar más que el tope. Se documenta como riesgo aceptado: la asignación la hacen pocos coordinadores y al inicio del semestre.

---

## ADR-004 Tarifa como dato con vigencia y cierre de mes inmutable

**Contexto.** Las tarifas y el porcentaje de recargo cambian casi cada semestre y con poco aviso (enunciado 5.2). Un mes cerrado no se recalcula ni se corrige (5.3).

**Decisión.**
1. `TariffPolicy` es un objeto de valor (`policy_id`, `effective_from`, `rate_cat_a`, `rate_cat_b`, `surcharge_percent`). `TariffPolicyRepository.get_effective_for(fecha)` devuelve la última vigente. Cambiar una tarifa es insertar una política nueva.
2. `MonthlyClosure` guarda las líneas de planilla y una copia de la política aplicada. Una vez guardado no se modifica.
3. En PostgreSQL, disparadores (`003_closed_month_immutability.sql`) impiden actualizar o borrar el cierre y sus líneas, y crear o cambiar turnos y marcas de un mes cerrado. El error usa SQLSTATE `SG001` y se traduce a `MonthClosureError`.

**Alternativas.**
- Tarifas en el código o en variables de entorno. Descartado: un cambio de tarifa no debe requerir redespliegue (QA-05).
- Recalcular meses viejos con la tarifa nueva. Descartado: contradice el enunciado.

**Consecuencias.** Un error en un mes cerrado se corrige fuera del sistema, como pide el enunciado. `POST /api/reset` de la demo usa `TRUNCATE`, que no dispara triggers por fila; por eso se apaga en producción con `COMPULAB_DEMO_ENDPOINTS=false`.

---

## ADR-005 Dependencias externas como `Protocol` en `compulab.domain.ports`

**Contexto.** El enunciado prohíbe acceso real a red, archivos o reloj dentro del dominio y pide declarar las dependencias como interfaces inyectadas.

**Decisión.** Todos los puertos son `typing.Protocol` en `src/compulab/domain/ports.py`: `ClockPort`, `NotificationPort`, `BecasFileExportPort`, `IdentityDirectoryPort` y nueve repositorios. Los casos de uso los reciben por constructor. Los servicios de dominio reciben datos ya cargados (listas de turnos, la hora actual), nunca puertos.

**Alternativas.**
- Clases abstractas (`abc.ABC`). Funcionan igual, pero obligan a los adaptadores a heredar; con `Protocol` basta con tener los métodos.
- Puertos en `compulab.application`. Descartado: los repositorios devuelven entidades del dominio y el contrato pertenece al dominio.

**Consecuencias.** `FakeClock`, `SpyNotificationAdapter`, `FakeIdentityDirectory` y los repositorios en memoria sirven como dobles. FF-02 hace cumplir que nadie llame `datetime.now()` en el dominio o la aplicación. Cada adaptador nuevo debe implementar todos los métodos del puerto; la prueba de paridad (`test_api_parity_with_sqlite`) lo cubre para PostgreSQL.

---

## ADR-006 Aislamiento frente a picos y frente al directorio

**Contexto.** En matrícula y finales los sistemas compartidos del campus se saturan, sobre todo el directorio. CompuLab no debe caer con ellos (QA-03).

**Decisión.**
1. **Implementado:** base de datos propia, en su contenedor, con límites de CPU y memoria para `app` y `db`; tiempos límite cortos de conexión y de consulta; gunicorn con concurrencia y cola acotadas.
2. **Diseño:** el adaptador real de `IdentityDirectoryPort` (OIDC o LDAP de solo lectura) consulta el directorio con un tiempo límite de 2 s, guarda la respuesta en caché con vencimiento de 15 minutos y abre un cortacircuitos tras fallos seguidos. Mientras está abierto, se acepta a los estudiantes con sesión vigente o en caché.
3. **Diseño:** sesiones del lado del servidor emitidas al iniciar sesión, para no confiar en el identificador que envía el cliente.

**Alternativas.**
- Consultar el directorio en cada solicitud sin caché. Descartado: la disponibilidad de CompuLab quedaría atada a la del directorio.
- Compartir la instancia de base de datos institucional. Descartado: la contención de conexiones y E/S de matrícula nos afectaría.

**Consecuencias.** Una cuenta dada de baja en el directorio podría seguir entrando hasta que venza la caché. La caché vive en el proceso, así que con varias réplicas cada una tiene la suya.

---

## ADR-007 Contenedores, Docker Compose y gunicorn en producción

**Contexto.** La infraestructura del TEC son contenedores Linux (R-01). El servidor de desarrollo de Flask no sirve para producción: un solo proceso, sin reemplazo de workers caídos.

**Decisión.**
- Imagen multietapa: Node 22 compila el frontend y la imagen final solo lleva Python 3.12, las dependencias, `src/`, `db/` y `frontend/dist`. Corre como usuario sin privilegios (uid 10001) con `HEALTHCHECK` sobre `/api/health`.
- `docker-compose.yml` define `app` y `db` con salud, orden de arranque, reinicio, límites de recursos, sistema de archivos de solo lectura y volumen para los datos. `compose.dev.yml` agrega lo de desarrollo (reloj simulado, base expuesta en localhost).
- gunicorn con workers `gthread` (2 x 4 por defecto), `timeout` de 30 s, reciclaje de workers y logs a stdout. Con SQLite fuerza un worker.
- El `entrypoint` aplica migraciones y luego hace `exec` de gunicorn.

**Alternativas.**
- uWSGI. Más opciones, pero más configuración y menos mantenido.
- Kubernetes. No sabemos si el TEC lo ofrece; compose corre en cualquier host con Docker y las mismas sondas de salud sirven para un orquestador.
- Nginx dentro del stack. El TEC ya tiene proxy inverso con TLS; agregar otro duplica la configuración.

**Consecuencias.** Escalar es subir `WEB_CONCURRENCY` o levantar más réplicas de `app` apuntando a la misma base. Compose no hace balanceo entre réplicas; eso queda en el proxy del TEC.

---

## ADR-008 PostgreSQL 14 en producción, SQLite solo en desarrollo y pruebas

**Contexto.** Producción exige PostgreSQL 14 (R-02). Al mismo tiempo, el README debe permitir instalar y correr las pruebas en pocas líneas, sin instalar una base de datos, y las pruebas de contrato deben usar dobles.

**Decisión.**
- `postgres_repos.py` (psycopg 3) implementa los nueve repositorios para producción. Una conexión por proceso, `statement_timeout` configurable, reconexión automática y traducción de errores de integridad.
- `sqlite_repos.py` implementa los mismos repositorios sobre un archivo SQLite en modo WAL, sin dependencias externas. Lo usan el servidor de desarrollo y las pruebas de la API.
- `in_memory_repos.py` sirve a las pruebas de contrato.
- `persistence.open_store()` elige por `COMPULAB_DATABASE_URL`: `postgresql://` usa PostgreSQL; vacío, SQLite en `data/compulab.db`.

**Alternativas.**
- Solo PostgreSQL, también en desarrollo. Más fiel, pero cada integrante necesitaría Docker o una instalación local para correr las pruebas, y el README crecería.
- Un ORM (SQLAlchemy) para abstraer ambos motores. Agrega una dependencia grande y no expresa `EXCLUDE USING gist`, que es justo lo que queremos de PostgreSQL.

**Riesgos.** SQLite no tiene las restricciones de exclusión, los índices parciales de unicidad ni los disparadores de mes cerrado; en desarrollo esas reglas dependen solo del dominio. Los tipos difieren (SQLite guarda fechas y decimales como texto).

**Cómo verificamos la paridad.** `tests/test_postgres_repos.py` corre en el CI contra `postgres:14-alpine` y falla el job si alguna prueba se salta. Incluye pruebas de ida y vuelta por repositorio, las restricciones, y `test_api_parity_with_sqlite`, que ejecuta la misma secuencia de llamadas HTTP contra ambos backends y compara las respuestas.

**Consecuencias.** Dos adaptadores que mantener. La prueba de paridad no detectó al principio que SQLite no guardaba `accepted_outside_availability` del turno. Se corrigió: SQLite tiene la columna (los archivos viejos la reciben con `ALTER TABLE` al abrirse) y `test_api_parity_with_sqlite` ahora asigna un turno fuera de disponibilidad y compara el estado releído en ambos backends.

---

## ADR-009 CI/CD con GitHub Actions y publicación en GHCR

**Contexto.** Queremos que cada cambio pase por las pruebas, las funciones de aptitud, las migraciones contra PostgreSQL 14 y una prueba de la imagen antes de integrarse. No hay presupuesto para servicios pagados ni nube externa para el sistema en funcionamiento.

**Decisión.**
- `ci.yml` en cada push a `main` y en cada pull request, cancelando ejecuciones viejas de la misma rama: jobs `backend` (Python 3.11 y 3.12: ruff y `scripts/check.py`), `postgres-integration` (servicio PostgreSQL 14, migraciones dos veces para probar idempotencia, pruebas de integración que fallan si se saltan), `frontend` (Node 22: `npm ci`, `tsc`, build, artefacto `dist`) y `docker` (build con caché y prueba de humo con compose).
- `release.yml` publica la imagen en `ghcr.io/<repositorio>` solo después de un CI verde. En `main` corre cuando `ci.yml` termina con éxito para un push (`workflow_run`) y construye el commit que CI probó (`head_sha`); con una etiqueta `vX.Y.Z`, primero comprueba que CI pasó en ese commit. Etiquetas de imagen `sha-<corto>`, `latest` (solo `main`) y semver, más SBOM y procedencia. La etiqueta de git debe coincidir con `compulab.__version__`. Las etiquetas crean un GitHub Release. Un job manual escribe las órdenes de despliegue para la infraestructura del TEC; no se conecta a ella.
- Dependabot propone actualizaciones semanales.

**Alternativas.**
- GitLab CI o Jenkins propios. Habría que hospedarlos; para un proyecto del curso no se justifica.
- Desplegar automáticamente desde GitHub. Descartado: la infraestructura del TEC no es alcanzable desde los ejecutores de GitHub y no queremos credenciales del TEC en el repositorio.

**Consecuencias.** GitHub se usa solo para construir y guardar imágenes; el sistema corre en el TEC (R-03). Una imagen que no pasó las pruebas nunca llega al registro. El despliegue es un paso manual documentado.

---

## ADR-010 Migraciones versionadas en archivos SQL

**Contexto.** El esquema de PostgreSQL va a cambiar. Varios contenedores pueden arrancar a la vez y no deben aplicar la misma migración dos veces. Las restricciones que nos importan (exclusión, disparadores) se escriben mejor en SQL directo.

**Decisión.** Archivos `db/migrations/NNN_descripcion.sql` aplicados en orden por `compulab.infrastructure.migrations` (`upgrade`, `status`, `--wait`). Cada migración corre en su transacción y queda registrada en `schema_migrations` con su checksum SHA-256. El runner toma un `pg_advisory_lock` para que dos procesos no migren a la vez. Si un archivo ya aplicado cambió, el runner se detiene con error. Una migración aplicada no se edita; se agrega otra.

**Alternativas.**
- Alembic. Útil con SQLAlchemy, que no usamos; además genera Python donde queremos SQL legible.
- Crear el esquema desde el código al arrancar, como hace el adaptador SQLite. Sirve para desarrollo, pero no deja historial ni detecta diferencias.

**Consecuencias.** Las migraciones solo avanzan; no hay bajada automática. La versión de esquema aplicada aparece en `GET /api/health/ready`. Pruebas: `test_repository_migrations_are_well_formed`, `test_invalid_and_duplicate_filenames_are_rejected`, `test_migrations_applied_once_and_recorded` y `test_edited_migration_is_detected`.

---

## ADR-011 Reglas de planilla: recargo por inicio del turno y tope en semanas que cruzan de mes

**Contexto.** El enunciado dice que se pagan con recargo "las horas de turnos que empiezan a las seis de la tarde o después" y que se paga lo trabajado según las marcas. Una primera versión decidía el recargo con la hora de entrada, lo que pagaba distinto a dos asistentes del mismo turno según llegaran a las 17:55 o a las 18:05. Además, una semana ISO puede empezar en un mes y terminar en el siguiente; si cada mes se calcula aislado, el tope semanal se podría pagar dos veces.

**Decisión.**
1. Se pagan las horas reales (entrada a salida). Si llevan recargo lo decide `Shift.qualifies_for_surcharge()`: el turno programado empieza a las 18:00 o después, o cae en sábado o domingo. `CloseMonthUseCase` carga el turno de cada marca con `ShiftRepository.get_by_id`; si falta, el cierre se rechaza (CU12-EXT-5).
2. Al cerrar el mes M, las marcas de M-1 que caen en semanas ISO que continúan en M consumen primero el tope de esa semana; las de M usan solo el remanente. Las marcas de M-1 no se vuelven a pagar. Para enero se mira diciembre del año anterior.

**Alternativas.**
- Recargo por hora de entrada. Descartado por lo explicado arriba.
- Partir cada marca en el minuto 18:00. No es lo que dice el enunciado: habla de turnos que empiezan a esa hora.
- Reiniciar el tope al inicio de cada mes. Pagaría horas sobre el tope en semanas que cruzan de mes.

**Consecuencias.** El cierre necesita el turno de cada marca y el mes anterior; son más lecturas, pero acotadas. Pruebas: CU12-POS-2b, CU12-POS-3b, CU12-POS-3c y `test_payroll_prior_week_records_consume_cap_but_are_not_paid`, `test_attendance_surcharge_follows_its_shift` en `tests/test_domain.py`.
