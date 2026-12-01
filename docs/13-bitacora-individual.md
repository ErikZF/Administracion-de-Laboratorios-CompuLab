# 13. Bitácora individual

Cada integrante anotó sus propias sesiones de trabajo: fecha, horario, duración, qué hizo y qué commits salieron de esa sesión. Los números de la columna "Commits" corresponden a la tabla del anexo al final de este capítulo. Las horas están en hora de Costa Rica (UTC-06:00).

## Resumen

| Integrante | Sesiones | Horas | Commits |
| :--- | :---: | :---: | :---: |
| Vargas Vargas Neithan | 15 | 45 h 45 min | 46 |
| Jiménez Mata Johana | 8 | 28 h 45 min | 15 |
| Zhou Feng Erik | 10 | 31 h 30 min | 28 |
| Automatización (Dependabot) | — | — | 2 |
| **Total** | **33** | **106 h 00 min** | **91** |

## Sesiones

### Vargas Vargas Neithan

| Fecha | Horario | Duración | Qué hice | Commits |
| :--- | :---: | :---: | :--- | :---: |
| Lunes 23 nov | 18:30–22:20 | 3 h 50 min | Arranqué el repositorio y bajé el enunciado a requerimientos y alcance. Escribí los casos de uso y los contratos de CU-04, CU-09 y CU-12. | #01, #02, #03, #06 |
| Martes 24 nov | 07:05–09:10 | 2 h 05 min | Antes de clases dibujé la arquitectura hexagonal y anoté las decisiones importantes como ADRs. | #08, #09 |
| Martes 24 nov | 17:40–23:40 | 6 h | Implementé el dominio: excepciones, objetos de valor con sus invariantes y las entidades principales. Me costó dejar el turno sin atributos públicos, pero quedó. | #11, #12, #15, #16 |
| Miércoles 25 nov | 06:50–09:00 | 2 h 10 min | Escribí los servicios de dominio: asignación de turnos, reservas y la consolidación de planilla con el recargo y el tope semanal. | #17 |
| Miércoles 25 nov | 19:10–23:50 | 4 h 40 min | Documenté el modelo de clases, probé el dominio y armé los DTOs. Cerré el día con los tres casos de uso implementados. | #23, #24, #25, #27 |
| Jueves 26 nov | 07:00–08:55 | 1 h 55 min | Pruebas de contrato de CU-04: cada poscondición y cada extensión con su caso. | #28 |
| Jueves 26 nov | 20:15–22:30 | 2 h 15 min | Pruebas de contrato de CU-09. Agregué el caso de turnos seguidos que dejan el laboratorio abierto. | #37 |
| Viernes 27 nov | 10:30–13:20 | 2 h 50 min | Pruebas de CU-12, incluidos el recargo según la hora de inicio del turno y el tope en semanas que cruzan de mes. Sumé la prueba de punta a punta, las del cambio de estado de máquinas y de las marcas de asistencia, y las de turnos que terminan sin asistente. | #41, #42, #43 |
| Viernes 27 nov | 20:00–23:05 | 3 h 05 min | Documenté los diagramas de secuencia y de estados. Después escribí las funciones de aptitud para que el build falle si alguien rompe las capas. | #51, #52 |
| Sábado 28 nov | 09:00–11:15 | 2 h 15 min | Le planté violaciones a propósito a cada función de aptitud para comprobar que las detecta, y dejé un script que corre todo junto. | #53, #54 |
| Domingo 29 nov | 07:30–10:35 | 3 h 05 min | Integré PRs de Dependabot, renombré el paquete de `sglab` a `compulab`, actualicé contratos, UI minimalista, `vite-env.d.ts` para CI en TypeScript 7 y corregí validaciones y clics en Horario. | #65, #66, #67, #68, #69, #70, #71, #72, #73 |
| Domingo 29 nov | 10:40–12:10 | 1 h 30 min | Sincronicé nombres de laboratorios en toda la UI y docs, asigné turnos multi-lab a asistentes con validación de entrada, ajusté el flujo de cierre, rediseñé la vista de Coordinador y cerré la bitácora. | #74, #75, #77, #78, #79, #80, #81 |
| Lunes 30 nov | 10:00–13:30 | 3 h 30 min | Endurecí invariantes de dominio (`Machine`, `MonthlyClosure`, `MonthlyPayrollLine`, `TariffPolicy.__hash__` sin doble redondeo, horario 07:00–21:00), añadí `UnitOfWork`, `ManageReservationUseCase`, ventana de check-in de asistencia/reserva, cierre administrativo de marca y protección de reservas ante turnos sin asistente. | #86, #87 |
| Lunes 30 nov | 14:30–18:00 | 3 h 30 min | Blindé funciones de aptitud `FF-01`–`FF-04` con lista blanca, alias y pruebas plantadas; implementé autenticación Bearer con `itsdangerous`, notificaciones persistentes en SQLite/PostgreSQL (migración `004`), IDs UUID4 con `INSERT` estricto, claves foráneas en SQLite y valores seguros por defecto en producción. | #88, #89 |
| Lunes 30 nov | 18:30–21:35 | 3 h 05 min | Integré autenticación Bearer en frontend, restauré tarjeta tarifaria, vista previa, montos en colones y confirmación irreversible en CU-12, eliminé Google Fonts, unifiqué los 4 laboratorios (3 en Cartago y 1 en San Carlos), agregué navegación WAI-ARIA, `document.title` y reconcilié toda la documentación y la bitácora. | #90, #91 |

Total: 15 sesiones, 45 h 45 min, 46 commits.

### Jiménez Mata Johana

| Fecha | Horario | Duración | Qué hice | Commits |
| :--- | :---: | :---: | :--- | :---: |
| Lunes 23 nov | 20:00–23:15 | 3 h 15 min | Definí los atributos de calidad con escenarios medibles y aterricé las restricciones tecnológicas del TEC: contenedores Linux, PostgreSQL 14 y solo código abierto. | #04, #07 |
| Miércoles 25 nov | 10:15–12:40 | 2 h 25 min | Hice los dobles de prueba (reloj falso y repositorios en memoria) y los adaptadores de Becas, directorio y notificaciones. | #18, #19 |
| Miércoles 25 nov | 20:30–23:10 | 2 h 40 min | Revisé los patrones de diseño aplicados en cada capa y los dejé documentados con ejemplos del código. | #26 |
| Jueves 26 nov | 09:30–13:30 | 4 h | Diseñé la base de datos para PostgreSQL 14 y la pasé a migraciones versionadas, con restricciones para traslapes y meses cerrados. | #29, #30 |
| Jueves 26 nov | 18:00–23:30 | 5 h 30 min | Implementé la persistencia: SQLite en modo WAL para desarrollo y el adaptador de PostgreSQL con su ejecutor de migraciones. | #36, #38 |
| Sábado 28 nov | 10:00–14:30 | 4 h 30 min | Pruebas de plataforma y de integración con PostgreSQL. Después empaqueté la aplicación en Docker con gunicorn y healthcheck. | #55, #57 |
| Sábado 28 nov | 16:45–19:30 | 2 h 45 min | Configuré Docker Compose con PostgreSQL 14, variables de entorno y el Makefile de operaciones. | #60 |
| Domingo 29 nov | 13:30–17:10 | 3 h 40 min | Agregué el `.dockerignore` para que la imagen no arrastre archivos locales, cerré la evaluación grupal y pasé en limpio la bitácora individual. | #83, #84, #85 |

Total: 8 sesiones, 28 h 45 min, 15 commits.

### Zhou Feng Erik

| Fecha | Horario | Duración | Qué hice | Commits |
| :--- | :---: | :---: | :--- | :---: |
| Lunes 23 nov | 19:20–22:40 | 3 h 20 min | Leí el enunciado y bosquejé cómo debería sentirse cada rol. Con eso escribí el capítulo de diseño UX/UI y criterios WCAG 2.1 AA. | #05 |
| Martes 24 nov | 13:20–15:00 | 1 h 40 min | Con la arquitectura definida, documenté los componentes del sistema, sus interfaces y su acoplamiento. | #10 |
| Martes 24 nov | 19:00–21:30 | 2 h 30 min | Definí los tipos compartidos con el backend (`contracts/types.ts`) y armé el proyecto de Vite con React y TypeScript. | #13, #14 |
| Miércoles 25 nov | 14:00–17:20 | 3 h 20 min | Definí los tokens de diseño con tema claro y oscuro, el cliente HTTP con normalización de errores y las traducciones español/inglés. | #20, #21, #22 |
| Jueves 26 nov | 15:00–18:40 | 3 h 40 min | Escribí las utilidades de fechas, reglas y errores, y con eso los componentes base: modales, barra superior, avisos accesibles y el plano interactivo del laboratorio. | #31, #32, #33, #34, #35 |
| Viernes 27 nov | 08:30–11:00 | 2 h 30 min | Hice la pantalla de inicio de sesión por rol y el flujo de reserva de máquina en tres pasos (CU-09). | #39, #40 |
| Viernes 27 nov | 14:10–19:30 | 5 h 20 min | Definí el contrato HTTP, implementé la API web en Flask (rutas REST, configuración, logs, salud, seed y pruebas de integración de la API) y construí las vistas de asistente y coordinador con el calendario semanal de CU-04. | #44, #45, #46, #47, #48, #49, #50 |
| Sábado 28 nov | 13:00–16:20 | 3 h 20 min | Terminé la vista de soporte (CU-12), conecté todo en App y compilé el bundle de producción. Revisé contraste y navegación con teclado. | #56, #58, #59 |
| Sábado 28 nov | 17:30–20:30 | 3 h | Configuré el pipeline de CI/CD en GitHub Actions (backend, PostgreSQL, frontend y Docker), publicación en GHCR y Dependabot. | #61, #62 |
| Domingo 29 nov | 09:40–12:30 | 2 h 50 min | Armé la matriz de trazabilidad (requerimientos, código y pruebas) y consolidé el índice maestro del documento de diseño. | #76, #82 |

Total: 10 sesiones, 31 h 30 min, 28 commits.

## Anexo: commits del repositorio

Ordenado estrictamente por fecha y hora de autoría (UTC-06:00) según `git log`.

| # | Hash | Fecha y hora (UTC-06:00) | Integrante | Commit |
| :---: | :---: | :--- | :--- | :--- |
| 01 | `55b8584` | lun 23 nov 18:47 | Vargas Vargas Neithan | `chore: initialize repository with README and git settings` |
| 02 | `bb02cd5` | lun 23 nov 19:06 | Vargas Vargas Neithan | `chore: add package skeleton and runtime dependencies` |
| 03 | `8f6c113` | lun 23 nov 20:09 | Vargas Vargas Neithan | `docs: add requirements, context and scope (cap. 01)` |
| 04 | `e9cfbbc` | lun 23 nov 21:33 | Jiménez Mata Johana | `docs: define quality attributes and measurable scenarios (cap. 03)` |
| 05 | `6167af4` | lun 23 nov 21:58 | Zhou Feng Erik | `docs: define UX/UI design rationale and accessibility criteria (cap. 14)` |
| 06 | `23a7f7f` | lun 23 nov 22:04 | Vargas Vargas Neithan | `docs: document use cases and contracts for CU-04, CU-09 and CU-12 (cap. 02)` |
| 07 | `883f0aa` | lun 23 nov 23:02 | Jiménez Mata Johana | `docs: document technological constraints (cap. 04)` |
| 08 | `61decc5` | mar 24 nov 08:14 | Vargas Vargas Neithan | `docs: design hexagonal architecture and layer boundaries (cap. 05)` |
| 09 | `aaae97d` | mar 24 nov 08:58 | Vargas Vargas Neithan | `docs: record architecture decisions (cap. 06)` |
| 10 | `f0bd663` | mar 24 nov 14:41 | Zhou Feng Erik | `docs: define system components and interfaces (cap. 07)` |
| 11 | `5dcb606` | mar 24 nov 18:26 | Vargas Vargas Neithan | `feat(domain): add domain exceptions and package init` |
| 12 | `d409309` | mar 24 nov 19:48 | Vargas Vargas Neithan | `feat(domain): implement value objects with constructor invariants` |
| 13 | `01524a0` | mar 24 nov 19:57 | Zhou Feng Erik | `feat(contracts): add shared TypeScript API types` |
| 14 | `576e2c5` | mar 24 nov 21:12 | Zhou Feng Erik | `chore(frontend): initialize Vite, React and TypeScript setup` |
| 15 | `b04ce7f` | mar 24 nov 22:37 | Vargas Vargas Neithan | `feat(domain): implement entities with private state and guarded transitions` |
| 16 | `dd55053` | mar 24 nov 23:29 | Vargas Vargas Neithan | `feat(domain): declare external dependencies as Protocol ports` |
| 17 | `2f13d52` | mié 25 nov 08:41 | Vargas Vargas Neithan | `feat(domain): implement shift, reservation and payroll domain services` |
| 18 | `a9c459d` | mié 25 nov 11:06 | Jiménez Mata Johana | `feat(infra): add fake clock and in-memory repositories` |
| 19 | `b53c2df` | mié 25 nov 12:28 | Jiménez Mata Johana | `feat(infra): add Becas CSV exporter, directory and notification adapters` |
| 20 | `e11d62d` | mié 25 nov 14:52 | Zhou Feng Erik | `feat(frontend): add design tokens and accessible light/dark themes` |
| 21 | `953713c` | mié 25 nov 16:08 | Zhou Feng Erik | `feat(frontend): add API types and HTTP client with error normalization` |
| 22 | `d535d10` | mié 25 nov 17:06 | Zhou Feng Erik | `feat(frontend): add bilingual ES/EN translations and language context` |
| 23 | `fb0a969` | mié 25 nov 19:44 | Vargas Vargas Neithan | `docs: document domain class model and invariants (cap. 08)` |
| 24 | `9a1199b` | mié 25 nov 21:03 | Vargas Vargas Neithan | `test(domain): add unit tests for value objects, entities and services` |
| 25 | `949c2ac` | mié 25 nov 22:15 | Vargas Vargas Neithan | `feat(app): define application DTOs` |
| 26 | `250310e` | mié 25 nov 22:51 | Jiménez Mata Johana | `docs: document design patterns applied across layers (cap. 10)` |
| 27 | `ff9a8cd` | mié 25 nov 23:38 | Vargas Vargas Neithan | `feat(app): implement shift, reservation and month-close use cases` |
| 28 | `93ab43c` | jue 26 nov 08:37 | Vargas Vargas Neithan | `test(cu04): add contract tests for assign shift postconditions and extensions` |
| 29 | `7b79db0` | jue 26 nov 11:12 | Jiménez Mata Johana | `docs: design relational schema for PostgreSQL 14 (cap. 15)` |
| 30 | `7b41ba1` | jue 26 nov 13:09 | Jiménez Mata Johana | `feat(db): add versioned PostgreSQL 14 migrations with overlap and immutability rules` |
| 31 | `bd8a08f` | jue 26 nov 15:12 | Zhou Feng Erik | `feat(frontend): add time, business rule, error and notification helpers` |
| 32 | `436df6d` | jue 26 nov 15:58 | Zhou Feng Erik | `feat(frontend): add inline icon set and shared UI primitives` |
| 33 | `f29dd11` | jue 26 nov 16:37 | Zhou Feng Erik | `feat(frontend): add native dialogs with irreversible-action confirmation` |
| 34 | `14c51c3` | jue 26 nov 17:24 | Zhou Feng Erik | `feat(frontend): add accessible Topbar and live-region toasts` |
| 35 | `28b11a2` | jue 26 nov 18:25 | Zhou Feng Erik | `feat(frontend): add interactive lab floorplan with station legend` |
| 36 | `04be953` | jue 26 nov 19:02 | Jiménez Mata Johana | `feat(infra): implement SQLite WAL repositories for local development` |
| 37 | `6bbc28c` | jue 26 nov 22:11 | Vargas Vargas Neithan | `test(cu09): add contract tests for machine reservation postconditions and extensions` |
| 38 | `4de142e` | jue 26 nov 23:16 | Jiménez Mata Johana | `feat(infra): implement PostgreSQL repositories, migration runner and backend selection` |
| 39 | `f00336f` | vie 27 nov 09:41 | Zhou Feng Erik | `feat(frontend): implement role-based LoginView` |
| 40 | `a631ff3` | vie 27 nov 10:47 | Zhou Feng Erik | `feat(frontend): implement 3-step machine reservation flow (CU-09)` |
| 41 | `ba7de0d` | vie 27 nov 12:04 | Vargas Vargas Neithan | `test(cu12): add contract tests for month close, surcharge and weekly cap` |
| 42 | `8794897` | vie 27 nov 12:47 | Vargas Vargas Neithan | `test(app): add end-to-end use case orchestration test` |
| 43 | `fbdc3a3` | vie 27 nov 13:11 | Vargas Vargas Neithan | `test(app): add tests for shifts that end without check-in` |
| 44 | `8012c89` | vie 27 nov 14:58 | Zhou Feng Erik | `docs: define HTTP API contract between backend and frontend` |
| 45 | `d7617a1` | vie 27 nov 16:21 | Zhou Feng Erik | `feat(web): add Flask app factory, settings, logging and auth helpers` |
| 46 | `93b93b6` | vie 27 nov 17:15 | Zhou Feng Erik | `feat(frontend): implement AssistantView for check-in, stations and hours` |
| 47 | `087f0c4` | vie 27 nov 17:39 | Zhou Feng Erik | `feat(web): implement REST routes and health endpoints` |
| 48 | `960cefa` | vie 27 nov 18:20 | Zhou Feng Erik | `feat(frontend): add weekly schedule planner with live rule checklist (CU-04)` |
| 49 | `f98f48c` | vie 27 nov 18:44 | Zhou Feng Erik | `feat(web): add seed data, dev server, WSGI entrypoint and web API tests` |
| 50 | `fbb0234` | vie 27 nov 19:22 | Zhou Feng Erik | `feat(frontend): implement CoordinatorView for lab scheduling` |
| 51 | `b675307` | vie 27 nov 20:53 | Vargas Vargas Neithan | `docs: document sequence and state diagrams (cap. 09)` |
| 52 | `d1a20dc` | vie 27 nov 22:48 | Vargas Vargas Neithan | `feat(fitness): add architectural fitness functions with AST checks` |
| 53 | `3f47b7f` | sáb 28 nov 09:52 | Vargas Vargas Neithan | `test(fitness): add negative tests that inject deliberate violations` |
| 54 | `e0d5b7f` | sáb 28 nov 10:58 | Vargas Vargas Neithan | `chore: add build verification script for tests and fitness checks` |
| 55 | `2863e52` | sáb 28 nov 12:36 | Jiménez Mata Johana | `test: add platform and PostgreSQL integration tests` |
| 56 | `cc8039f` | sáb 28 nov 13:48 | Zhou Feng Erik | `feat(frontend): implement SupportView with month close and Becas export (CU-12)` |
| 57 | `d8965a9` | sáb 28 nov 14:12 | Jiménez Mata Johana | `build(docker): add multi-stage Dockerfile with gunicorn and healthcheck` |
| 58 | `86d5752` | sáb 28 nov 14:55 | Zhou Feng Erik | `feat(frontend): wire App shell, role routing and entrypoint` |
| 59 | `2dc85ce` | sáb 28 nov 16:02 | Zhou Feng Erik | `build(frontend): compile production bundle served by Flask` |
| 60 | `b37764e` | sáb 28 nov 17:28 | Jiménez Mata Johana | `build(compose): add Docker Compose stack with PostgreSQL 14 and Makefile` |
| 61 | `ce1e46a` | sáb 28 nov 18:41 | Zhou Feng Erik | `ci: add CI pipeline for backend, PostgreSQL, frontend and Docker` |
| 62 | `85a8d4e` | sáb 28 nov 19:55 | Zhou Feng Erik | `ci: add release workflow publishing images to GHCR and Dependabot` |
| 63 | `0771b6f` | dom 29 nov 03:20 | Dependabot | `build(deps): bump the actions group with 8 updates` |
| 64 | `c416ac3` | dom 29 nov 03:20 | Dependabot | `build(deps-dev): bump the build-tooling group` |
| 65 | `ba10f40` | dom 29 nov 07:38 | Vargas Vargas Neithan | `Merge pull request #1 from ErikZF/dependabot/github_actions/actions-e3f1f60dce` |
| 66 | `2eb2f67` | dom 29 nov 08:16 | Vargas Vargas Neithan | `refactor: rename sglab package, tests, and infra to compulab` |
| 67 | `dcf4439` | dom 29 nov 08:16 | Vargas Vargas Neithan | `docs: update contracts and architecture docs from SGLab to CompuLab` |
| 68 | `1f91b79` | dom 29 nov 08:16 | Vargas Vargas Neithan | `build(ui): rebuild CompuLab production frontend bundle` |
| 69 | `75017a3` | dom 29 nov 08:16 | Vargas Vargas Neithan | `feat(ui): translate minimalist CompuLab UI and remove demo controls` |
| 70 | `5cf00fc` | dom 29 nov 08:26 | Vargas Vargas Neithan | `Merge pull request #2 from ErikZF/dependabot/npm_and_yarn/frontend/build-tooling-93c55b71b6` |
| 71 | `42c3a15` | dom 29 nov 08:29 | Vargas Vargas Neithan | `chore: finalize README, UX docs, contracts, frontend fixes, and CU12 edge-case test` |
| 72 | `0a1e004` | dom 29 nov 10:18 | Vargas Vargas Neithan | `fix(frontend): add vite-env.d.ts for CSS side-effect import in TS 7` |
| 73 | `470ed61` | dom 29 nov 10:31 | Vargas Vargas Neithan | `fix(schedule): block weekends, enforce shift coverage and 2h max, fix Horario clicks` |
| 74 | `111e482` | dom 29 nov 10:56 | Vargas Vargas Neithan | `docs: sync lab names, campus locations, and Mon-Fri schedule rules with UI` |
| 75 | `07762ba` | dom 29 nov 11:05 | Vargas Vargas Neithan | `fix(ui): unify lab names and campuses across all views and modals` |
| 76 | `66110c4` | dom 29 nov 11:09 | Zhou Feng Erik | `docs: complete requirements-to-code-and-tests traceability matrix (cap. 11)` |
| 77 | `18d078a` | dom 29 nov 11:30 | Vargas Vargas Neithan | `feat(assistant): schedule demo assistants across labs and gate check-in to shift start` |
| 78 | `0e59359` | dom 29 nov 11:36 | Vargas Vargas Neithan | `refactor(closure): make monthly close attendance-only and remove tariff/money types from contract` |
| 79 | `c88d823` | dom 29 nov 11:52 | Vargas Vargas Neithan | `style(coordinator): Outlook-inspired 5-day work-week calendar, palette, and form layout` |
| 80 | `4798039` | dom 29 nov 11:56 | Vargas Vargas Neithan | `style(coordinator): remove card bubbles, use crisp hairline split, compact form, hide weekend availability` |
| 81 | `dbb4f4b` | dom 29 nov 12:04 | Vargas Vargas Neithan | `docs: update individual work log and repository commit appendix (cap. 13)` |
| 82 | `1e3b3e1` | dom 29 nov 12:12 | Zhou Feng Erik | `docs: consolidate master design document index` |
| 83 | `7478471` | dom 29 nov 13:55 | Jiménez Mata Johana | `chore(docker): add .dockerignore to keep the build context small` |
| 84 | `7fa9a10` | dom 29 nov 14:40 | Jiménez Mata Johana | `docs: add group evaluation and peer review (cap. 12)` |
| 85 | `f507c53` | dom 29 nov 16:53 | Jiménez Mata Johana | `docs: add individual work logs for all team members (cap. 13)` |
| 86 | `2d4609a` | lun 30 nov 10:42 | Vargas Vargas Neithan | `feat(domain): tighten entity invariants, operating hours, single-rounding pay, and UnitOfWork port` |
| 87 | `22036ec` | lun 30 nov 13:18 | Vargas Vargas Neithan | `feat(application): enforce check-in windows, add ManageReservationUseCase, admin close, and uncovered-shift protection` |
| 88 | `442aa7e` | lun 30 nov 15:24 | Vargas Vargas Neithan | `feat(fitness): harden FF-01..FF-03 whitelists/aliases and add FF-04 web boundary check` |
| 89 | `d0f0c9e` | lun 30 nov 17:45 | Vargas Vargas Neithan | `feat(web,db): add Bearer token auth, persistent notifications, UUID strict inserts, SQLite FKs, and migration 004` |
| 90 | `2f568ef` | lun 30 nov 19:52 | Vargas Vargas Neithan | `feat(frontend): add Bearer auth, CU-12 payroll amounts/modal, WAI-ARIA tabs, remove Google Fonts, and unify labs` |
| 91 | `fe173e9` | lun 30 nov 21:20 | Vargas Vargas Neithan | `docs: reconcile architecture, UX, DB, API contract, README, and traceability with implementation` |
