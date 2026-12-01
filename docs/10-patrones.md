# 10. Patrones

Para cada patrón indicamos el problema que resuelve aquí y dónde está en el código. No listamos patrones que el framework aplica por su cuenta.

## 1. Arquitectónicos

| Patrón | Problema en CompuLab | Dónde |
| :--- | :--- | :--- |
| Puertos y adaptadores (hexagonal) | Las reglas no deben depender de Flask, de la base ni del reloj, y deben probarse con dobles. | `domain/ports.py`; adaptadores en `infrastructure/`; adaptador primario en `web/`. FF-01 y FF-02 lo hacen cumplir. |
| Capas con dependencias hacia adentro | Evitar que la lógica se filtre a la capa web o que el dominio importe infraestructura. | `web -> application -> domain`; `infrastructure -> domain`. |
| Raíz de composición | Un solo lugar decide qué adaptadores se usan en cada ambiente. | `web/seed.py` (`create_persistent_container`, `create_seeded_container`) y `infrastructure/persistence.py` (`open_store`). |
| Aplicación sin estado propio (12 factores) | Escalar con más procesos o réplicas sin que cada uno tenga datos distintos. | Estado en PostgreSQL; configuración por entorno en `web/config.py`; logs a stdout. |
| Mamparos (bulkhead) | Que un pico en otro sistema o en la base no se lleve todo. | Contenedores separados con límites de CPU y memoria en `docker-compose.yml`. |
| Sondas de salud | Distinguir "el proceso vive" de "puede atender". | `web/health.py`, `HEALTHCHECK` del `Dockerfile`, `healthcheck` de compose. |

## 2. Dominio (DDD táctico)

| Patrón | Problema | Dónde |
| :--- | :--- | :--- |
| Entidad con invariantes | Que no exista un turno sin asistente, una reserva de 3 h o un cierre con mes 13. | `domain/entities.py`; validación en cada `__init__`. |
| Objeto de valor | Franjas, montos, disponibilidad y tarifas se comparan por valor y no cambian. | `TimeSlot`, `Money`, `AvailabilityBlock`, `TariffPolicy` en `value_objects.py`. |
| Servicio de dominio | Reglas que necesitan varias entidades a la vez: traslapes entre laboratorios, apertura por turnos, tope semanal en planilla. | `ShiftAssignmentDomainService`, `MachineReservationDomainService`, `PayrollConsolidationDomainService` en `services.py`. |
| Repositorio | Los casos de uso piden entidades sin saber de SQL. | Nueve `Protocol` en `ports.py`; tres implementaciones (PostgreSQL, SQLite, memoria). |
| Instantánea inmutable | Un mes cerrado no cambia aunque cambien tarifas o datos. | `MonthlyClosure` guarda líneas y copia de `TariffPolicy`; disparadores en `003_closed_month_immutability.sql`. |

## 3. Diseño

| Patrón | Problema | Dónde |
| :--- | :--- | :--- |
| Inyección de dependencias por constructor | Cambiar reloj, avisos, exportador, unidad de trabajo o repositorios en pruebas. | Constructores de los ocho casos de uso en `use_cases.py`. |
| Comando / DTO | Entrada inmutable y resultados tipados de los casos de uso; internamente los resultados entregan entidades del dominio a los serializadores del adaptador web (`serializers.py`), que las proyectan a DTOs JSON inmutables sobre HTTP sin exponer entidades mutables a clientes externos. | `application/dtos.py` (`@dataclass(frozen=True)`) y `web/serializers.py`. |
| Objeto de valor / Política por vigencia (Effective-Dated Policy) | El cálculo del pago depende de tarifas y recargos configurables por fecha de vigencia sin condicionales rígidos ni redespliegues. | `TariffPolicy.calculate_pay`, seleccionada por fecha con `TariffPolicyRepository.get_effective_for`. |
| Unidad de trabajo (`UnitOfWork`) | Garantizar atomicidad todo-o-nada en casos de uso con múltiples escrituras en BD. | `UnitOfWork` en `domain/ports.py`; `transaction()` en `SqliteDatabase` y `PostgresDatabase`, usado por `ChangeMachineStatusUseCase`, `MarkUncoveredShiftsUseCase`, `CloseMonthUseCase` y `ManageReservationUseCase`. |
| Transiciones protegidas (variante simple de State) | Evitar cambios ilegales como completar una reserva que nunca tuvo llegada. | Métodos `check_in`, `release_no_show`, `cancel_by_*`, `complete`, `mark_uncovered`, `resign`... que revisan el estado actual. |
| Cláusula de guarda | Fallar temprano con un error específico por regla. | `assign_shift`, `reserve_machine`, `CloseMonthUseCase.execute`. |
| Traductor de errores | Que una violación de restricción de PostgreSQL llegue al usuario como la misma regla de negocio y no como 500. | `translate_db_error` en `postgres_repos.py`; `ERROR_MAPPING` en `serializers.py`. |
| Doble de prueba (fake, spy) | Probar contratos sin base de datos, red ni reloj. | `FakeClock`, `InMemoryNotificationAdapter` (alias `SpyNotificationAdapter`), `StaticIdentityDirectory`, `InMemory*Repository`, `NoOpUnitOfWork`. |
| Fábrica | Elegir backend de persistencia por URL. | `open_store`, `open_postgres_store`, `open_sqlite_store`. |

## 4. Operación

| Patrón | Problema | Dónde |
| :--- | :--- | :--- |
| Migraciones versionadas con candado | Varias instancias arrancando a la vez sin aplicar dos veces la misma migración. | `infrastructure/migrations.py`, `pg_advisory_lock(74201001)`. |
| Siembra única entre procesos | Que dos workers no carguen la demo dos veces. | `PostgresDatabase.init_lock()` con `pg_advisory_lock(74201002)`. |
| Tiempo límite | Que una consulta o un worker lento no acumulen solicitudes. | `statement_timeout`, `connect_timeout`, `timeout` de gunicorn. |
| Reintento acotado | La base tarda en estar lista al arrancar el stack. | `migrations.wait_for_database` (`--wait`), reconexión única en `PostgresDatabase.run`. |
| Identificador de correlación | Seguir una solicitud en los logs. | `X-Request-ID` en `web/app.py` y en el formato de acceso de gunicorn. |

## 5. Funciones de aptitud como gobierno de la arquitectura

FF-01 (capas y lista blanca de dominio), FF-02 (pureza del dominio y la aplicación con resolución de alias), FF-03 (atributos privados y prohibición de `setattr` en todo `domain/`) y FF-04 (rutas web delegando escrituras solo a casos de uso) analizan el AST en `src/compulab/fitness/checks.py` y fallan el build desde `scripts/check.py`. Cada una tiene una prueba que le planta una violación ([capítulo 03](03-atributos-calidad.md)). Son la forma de que los patrones de las secciones 1 y 2 no se degraden con el tiempo.
