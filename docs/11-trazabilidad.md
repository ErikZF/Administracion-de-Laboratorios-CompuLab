# 11. Trazabilidad

Cada fila une un requerimiento o regla con el código que lo implementa, las pruebas que lo verifican (nombre exacto) y, cuando aplica, la función de aptitud que protege la decisión de diseño. Las rutas de código son relativas a `src/compulab/`; las pruebas están en `tests/`.

## 1. Inventario de pruebas

`PYTHONPATH=src python scripts/check.py` corre FF-01 a FF-04 y después 153 pruebas `unittest`. Las 18 de `test_postgres_repos.py` se saltan si no existe `COMPULAB_TEST_DATABASE_URL`; en el CI corren contra PostgreSQL 14 y el job falla si alguna se salta.

| Archivo | Pruebas | Qué cubre | Dobles o base |
| :--- | :---: | :--- | :--- |
| `test_cu04_assign_shift.py` | 11 | Contrato de CU-04 | Repositorios en memoria, `InMemoryNotificationAdapter` |
| `test_cu09_reserve_machine.py` | 11 | Contrato de CU-09 | Memoria, `FakeClock`, `StaticIdentityDirectory`, spy |
| `test_cu12_close_month.py` | 16 | Contrato de CU-12, formato CSV y sanitización contra fórmulas | Memoria, `FakeClock`, `CsvBecasFileExporter`, spy |
| `test_uncovered_shifts.py` | 10 | Turnos que terminan sin marca (`MarkUncoveredShiftsUseCase`) y protección contra no-show sin asistente (A8) | Memoria, `FakeClock`, spy |
| `test_domain.py` | 12 | Objetos de valor, entidades, invariantes, horarios `07:00–21:00`, redondeo único y servicios | Ninguno |
| `test_use_cases.py` | 19 | Casos de uso encadenados, `ManageReservationUseCase` (C3), cambio de estado de máquinas, marcas de asistencia (C2), cierre administrativo (M9) e `insert` estricto | Memoria, `FakeClock`, spy |
| `test_fitness.py` | 5 | FF-01 a FF-04 con violaciones plantadas y verificación sobre el código real | Directorios temporales |
| `test_web_api.py` | 34 | API HTTP, tokens Bearer (A1), impersonación 403, notificaciones por usuario (A7), A8, C1, C2, C3, M9 | SQLite en memoria o archivo temporal |
| `test_platform.py` | 17 | Configuración, producción sin endpoints demo (A2), `UnitOfWork`, FKs SQLite, notificaciones, salud, cabeceras, migraciones, reloj | SQLite en memoria |
| `test_postgres_repos.py` | 18 | Adaptador PostgreSQL, restricciones, `notifications`, `INSERT` estricto (A3), paridad | PostgreSQL 14 real |
| **Total** | **153** | | |

## 2. Contratos: poscondiciones y extensiones

El enunciado pide al menos una prueba por poscondición y por extensión. Todas usan dobles, no base de datos.

| ID | Prueba | | ID | Prueba |
| :--- | :--- | :--- | :--- | :--- |
| CU04-POS-1 | `test_cu04_pos1_creates_and_persists_scheduled_shift_with_single_assistant` | | CU04-EXT-1 | `test_cu04_ext1_rejects_lab_coordinator_managing_another_lab` |
| CU04-POS-2 | `test_cu04_pos2_increments_weekly_hours_within_becas_cap` | | CU04-EXT-2 | `test_cu04_ext2_rejects_inactive_resigned_or_dismissed_assistant` |
| CU04-POS-3 | `test_cu04_pos3_allows_outside_availability_when_assistant_accepts_override` | | CU04-EXT-3 | `test_cu04_ext3_rejects_assistant_overlap_across_different_labs_and_campuses` |
| Variante soporte | `test_cu04_support_coordinator_can_assign_shifts_across_both_campuses` | | CU04-EXT-4 | `test_cu04_ext4_rejects_shift_exceeding_weekly_becas_cap` |
| | | | CU04-EXT-5 | `test_cu04_ext5_rejects_undeclared_availability_without_assistant_override` |
| | | | CU04-EXT-6 | `test_cu04_ext6_rejects_overlapping_shift_already_scheduled_in_same_lab` |
| | | | CU04-EXT-7 | `test_cu04_ext7_rejects_shift_in_the_past` |
| CU09-POS-1 | `test_cu09_pos1_creates_active_reservation_inside_covering_shift` | | CU09-EXT-1 | `test_cu09_ext1_rejects_out_of_service_or_wrong_lab_machine` |
| CU09-POS-1b | `test_cu09_pos1b_accepts_slot_covered_by_contiguous_shifts` | | CU09-EXT-2 | `test_cu09_ext2_rejects_reservation_when_lab_is_closed_or_shift_partial` |
| CU09-POS-2 | `test_cu09_pos2_occupies_machine_and_accumulates_weekly_hours_up_to_6h` | | CU09-EXT-3 | `test_cu09_ext3_rejects_reservation_longer_than_2_hours` |
| CU09-POS-3 | `test_cu09_pos3_releases_noshow_reservation_after_15_minutes` | | CU09-EXT-4 | `test_cu09_ext4_rejects_second_simultaneous_active_reservation_for_student` |
| | | | CU09-EXT-5 | `test_cu09_ext5_rejects_exceeding_6_weekly_reserved_hours` |
| | | | CU09-EXT-6 | `test_cu09_ext6_rejects_overlapping_reservation_on_same_machine` |
| | | | CU09-EXT-7 | `test_cu09_ext7_rejects_reservation_in_the_past` |
| CU12-POS-1 | `test_cu12_pos1_closes_month_using_actual_attendance_not_scheduled_hours` | | CU12-EXT-1 | `test_cu12_ext1_rejects_reclosing_already_closed_month` |
| CU12-POS-2 | `test_cu12_pos2_applies_configurable_surcharge_for_1800_and_weekend_shifts` | | CU12-EXT-2 | `test_cu12_ext2_rejects_closing_before_first_day_of_next_month` |
| CU12-POS-2b | `test_cu12_pos2b_surcharge_follows_shift_start_not_check_in` | | CU12-EXT-3 | `test_cu12_ext3_rejects_closing_when_no_tariff_policy_exists` |
| CU12-POS-3 | `test_cu12_pos3_excludes_weekly_excess_hours_from_pay_and_notifies_support_coord` | | CU12-EXT-4 | `test_cu12_ext4_rejects_closing_when_open_attendance_record_exists` |
| CU12-POS-3b | `test_cu12_pos3b_weekly_cap_spans_month_boundary` | | CU12-EXT-5 | `test_cu12_ext5_rejects_closing_when_attendance_shift_is_missing` |
| CU12-POS-3c | `test_cu12_pos3c_weekly_cap_spans_year_boundary_when_closing_january` | | CU12-EXT-6 | `test_cu12_ext6_rejects_closing_by_non_support_coordinator` |
| CU12-POS-4 | `test_cu12_pos4_exports_becas_csv_artifact_with_consolidated_totals` | | | |

Recorrido completo de los tres: `test_end_to_end_shift_reservation_noshow_and_month_closure` (`test_use_cases.py`).

## 3. Requerimientos funcionales

| RF | Código | Pruebas |
| :--- | :--- | :--- |
| RF-01, RF-02, RF-06 | Diseño: `Application`, `Interview`, `ShiftOffer` ([capítulo 08](08-clases.md), sección 4) | — |
| RF-03 | `domain/entities.py`: `Assistant.resign`, `Assistant.dismiss`, `Assistant.assert_active` | `test_coordinator_and_assistant_invariants`, `test_cu04_ext2_rejects_inactive_resigned_or_dismissed_assistant` |
| RF-04 | `Assistant.update_weekly_cap` | `test_coordinator_and_assistant_invariants` |
| RF-05 | `application/use_cases.py`: `AssignShiftUseCase.execute`; `domain/services.py`: `ShiftAssignmentDomainService.assign_shift`; `web/routes.py`: `assign_shift` | Tests de CU-04 (sección 2), `test_shift_assignment_rules`, `test_assign_shift_success_and_error_mappings`, `test_assign_shift_that_starts_in_the_past_is_rejected`, `test_assistant_accepted_override_must_be_a_json_boolean` |
| RF-07 | `application/use_cases.py`: `RecordAttendanceUseCase.check_in`, `check_out`, `admin_close_open_record` (ventana `[inicio - 15 min, fin)`, asistente activo, cierre administrativo con motivo); `AttendanceRecord.close_attendance`; `web/routes.py`: `mark_attendance`, `admin_close_attendance` | `test_check_in_rejects_too_early_too_late_inactive_closed_month_and_duplicate_shift`, `test_admin_close_open_record_by_authorized_coordinator`, `test_c2_early_and_inactive_assistant_attendance_checkin_rejected`, `test_m9_admin_close_open_attendance_record`, `test_attendance_mark_clock_advance_and_reset`, `test_attendance_mark_input_and_not_found_errors`, `test_checkout_in_the_same_minute_returns_attendance_too_short`, `test_attendance_by_month_and_assistant` |
| RF-08 | `application/use_cases.py`: `MarkUncoveredShiftsUseCase.execute`; `Shift.mark_uncovered`; `ShiftRepository.list_scheduled_ended_by`; `domain/services.py`: `is_slot_covered`; `web/seed.py`: `settle_expired_reservations`. El listado de turnos sin asignar sigue en diseño (CU-07) | `tests/test_uncovered_shifts.py` (10 pruebas), `test_shift_ending_without_checkin_becomes_uncovered_and_notifies`, `test_api_parity_with_sqlite` |
| RF-09 | `MachineReservationDomainService._is_lab_open_during`; `web/serializers.py`: `build_state_payload` (`is_open_now`) | `test_cu09_pos1b_accepts_slot_covered_by_contiguous_shifts`, `test_cu09_ext2_rejects_reservation_when_lab_is_closed_or_shift_partial`, `test_get_state_returns_seeded_snapshot_with_no_store_header` |
| RF-10 | `application/use_cases.py`: `ChangeMachineStatusUseCase` (`execute`, `mark_out_of_service`, `mark_repaired`; solo el asistente de turno en ese laboratorio la saca de servicio); `Machine.mark_out_of_service`, `Machine.mark_repaired`, `Reservation.cancel_by_system`; `web/routes.py`: `toggle_machine_status` | `test_on_duty_assistant_marks_out_of_service_cancelling_future_pending_reservations`, `test_inactive_assistant_cannot_change_machine_status`, `test_toggle_machine_status`, `test_toggle_machine_status_only_by_the_on_duty_assistant_or_a_coordinator`, `test_out_of_service_cancels_only_pending_reservations_and_notifies` |
| RF-11 | `ReserveMachineUseCase.execute`; `ManageReservationUseCase`; `MachineReservationDomainService.reserve_machine`; `web/routes.py`: `create_reservation` | Tests de CU-09 (sección 2), `test_machine_reservation_rules`, `test_reservations_lifecycle_noshows_checkin_cancel`, `test_check_in_authorization_and_early_window`, `test_cancel_and_complete_authorization`, `test_c3_reservation_checkin_guards_and_authorization` |
| RF-12 | `ReleaseNoShowReservationsUseCase.execute` (verifica cobertura con marca para no culpar al estudiante cuando el turno quedó sin asistente); `Reservation.is_no_show`, `release_no_show`, `check_in`; `web/seed.py`: `settle_expired_reservations` | `test_cu09_pos3_releases_noshow_reservation_after_15_minutes`, `test_reservation_lifecycle_and_no_show`, `test_noshow_is_released_automatically_after_grace_period`, `test_noshow_release_does_not_blame_student_when_shift_has_no_checkin`, `test_noshow_release_still_releases_when_assistant_checked_in`, `test_a8_overdue_reservation_with_uncovered_shift_cancelled_not_noshow`, `test_machines_reservations_and_noshow_scan` |
| RF-13 | Parcial: `build_state_payload` (`weekly_reserved_hours`, `out_of_service_count`, `weekly_occupancy_percent`) | `test_get_state_returns_seeded_snapshot_with_no_store_header` |
| RF-14 | `CloseMonthUseCase.execute`, `CloseMonthUseCase._load_shifts`; `PayrollConsolidationDomainService.consolidate_month`, `_prior_week_hours`; `web/routes.py`: `close_payroll_month` | Tests de CU-12 (sección 2), `test_cu12_ext4_rejects_closing_when_open_attendance_in_previous_month_straddling_week`, `test_payroll_consolidation_weekly_cap_and_surcharge`, `test_payroll_prior_week_records_consume_cap_but_are_not_paid`, `test_payroll_close_and_export` |
| RF-15 | `infrastructure/exporters.py`: `CsvBecasFileExporter.export_monthly_payroll` (incluye `period`, `student_id`, neutralización de fórmulas y `# TOTAL`); `web/routes.py`: `export_payroll` | `test_cu12_pos4_exports_becas_csv_artifact_with_consolidated_totals`, `test_becas_csv_neutralizes_formula_injection`, `test_payroll_close_and_export`, `test_payroll_export_works_after_restart_from_the_stored_closure`, `test_workers_share_state_through_the_database` |
| RF-16 | `domain/value_objects.py`: `TariffPolicy`; `TariffPolicyRepository.get_effective_for` | `test_availability_and_money_and_tariff`, `test_tariff_policy_hash_and_single_rounding`, `test_cu12_ext3_rejects_closing_when_no_tariff_policy_exists`, `test_tariff_policy_effective_date` |
| RF-17 | `web/auth.py`: `authenticate_user`, `issue_auth_token`, `verify_auth_token`; `web/routes.py`: `login`, `_require_auth`, `_check_impersonation` | `test_auth_login_success_and_invalid_credentials`, `test_unauthenticated_protected_endpoints_return_401`, `test_impersonation_returns_403_authorization_error`, `test_students_credentials_and_meta` |

## 4. Reglas de negocio

| RN | Dominio | Base de datos (PostgreSQL) | Pruebas |
| :--- | :--- | :--- | :--- |
| RN-01 | `Shift` (un `assistant_id`); `assign_shift` rechaza traslape en el laboratorio | — | `test_cu04_pos1_creates_and_persists_scheduled_shift_with_single_assistant`, `test_cu04_ext6_rejects_overlapping_shift_already_scheduled_in_same_lab` |
| RN-02 | `assign_shift`, `TimeSlot.overlaps_with` | `ex_shifts_assistant_no_overlap` | `test_cu04_ext3_rejects_assistant_overlap_across_different_labs_and_campuses`, `test_overlapping_shifts_for_one_assistant_are_rejected_across_labs` |
| RN-03 | `assign_shift` (suma semanal) | — | `test_cu04_pos2_increments_weekly_hours_within_becas_cap`, `test_cu04_ext4_rejects_shift_exceeding_weekly_becas_cap`, `test_coverage_schedule_uses_real_personas_and_respects_caps` |
| RN-04 | `Assistant.is_available_for`, `AvailabilityBlock.covers`; `Shift.accepted_outside_availability` se guarda en ambos adaptadores | columna `shifts.accepted_outside_availability` | `test_cu04_pos3_allows_outside_availability_when_assistant_accepts_override`, `test_cu04_ext5_rejects_undeclared_availability_without_assistant_override`, `test_sqlite_keeps_accepted_outside_availability_and_migrates_old_files`, `test_api_parity_with_sqlite` |
| RN-05 | `Assistant.assert_active` | `CHECK` de `status` | `test_cu04_ext2_rejects_inactive_resigned_or_dismissed_assistant` |
| RN-06 | `Coordinator.assert_can_manage_lab` | `ck_coordinators_role_lab` | `test_cu04_ext1_rejects_lab_coordinator_managing_another_lab`, `test_cu04_support_coordinator_can_assign_shifts_across_both_campuses` |
| RN-07, RN-08 | Diseño (`ShiftOffer`) | — | — |
| RN-09 | `AttendanceRecord.worked_hours`, `consolidate_month` | — | `test_cu12_pos1_closes_month_using_actual_attendance_not_scheduled_hours` |
| RN-10 | `_is_lab_open_during` | — | `test_cu09_pos1_creates_active_reservation_inside_covering_shift`, `test_cu09_pos1b_accepts_slot_covered_by_contiguous_shifts`, `test_cu09_ext2_rejects_reservation_when_lab_is_closed_or_shift_partial` |
| RN-11 | `Reservation.MAX_DURATION_HOURS` en el constructor | `ck_reservations_max_two_hours` | `test_cu09_ext3_rejects_reservation_longer_than_2_hours` |
| RN-12 | `reserve_machine`, `Reservation.is_occupying`, `counts_toward_weekly_limit` | `uq_reservations_one_occupying_per_student` | `test_cu09_pos2_occupies_machine_and_accumulates_weekly_hours_up_to_6h`, `test_cu09_ext4_rejects_second_simultaneous_active_reservation_for_student`, `test_cu09_ext5_rejects_exceeding_6_weekly_reserved_hours`, `test_machine_overlap_and_one_active_reservation_per_student` |
| RN-13 | `Reservation.NO_SHOW_GRACE_MINUTES`, `is_no_show` | `idx_reservations_active_start` | `test_cu09_pos3_releases_noshow_reservation_after_15_minutes`, `test_noshow_is_released_automatically_after_grace_period` |
| RN-14 | `Machine.assert_in_service`; `ChangeMachineStatusUseCase` | `ex_reservations_machine_no_overlap` | `test_cu09_ext1_rejects_out_of_service_or_wrong_lab_machine`, `test_cu09_ext6_rejects_overlapping_reservation_on_same_machine`, `test_on_duty_assistant_marks_out_of_service_cancelling_future_pending_reservations`, `test_out_of_service_cancels_only_pending_reservations_and_notifies` |
| RN-15 | `Shift.qualifies_for_surcharge`, `AttendanceRecord.qualifies_for_surcharge`, `TariffPolicy.surcharge_rate_for` | — | `test_cu12_pos2_applies_configurable_surcharge_for_1800_and_weekend_shifts`, `test_cu12_pos2b_surcharge_follows_shift_start_not_check_in`, `test_attendance_surcharge_follows_its_shift` |
| RN-16 | `consolidate_month`, `_prior_week_hours`; avisos en `CloseMonthUseCase.execute` | — | `test_cu12_pos3_excludes_weekly_excess_hours_from_pay_and_notifies_support_coord`, `test_cu12_pos3b_weekly_cap_spans_month_boundary`, `test_cu12_pos3c_weekly_cap_spans_year_boundary_when_closing_january`, `test_payroll_prior_week_records_consume_cap_but_are_not_paid` |
| RN-17 | `MonthlyClosure` sin métodos de cambio; `CloseMonthUseCase` rechaza recierre; `MarkUncoveredShiftsUseCase` no toca turnos de un mes cerrado | `trg_monthly_closures_immutable`, `trg_payroll_lines_immutable`, `trg_shifts_closed_month`, `trg_attendance_closed_month`, `monthly_closures_pkey` | `test_cu12_ext1_rejects_reclosing_already_closed_month`, `test_closed_month_is_immutable`, `test_workers_share_state_through_the_database`, `test_shifts_of_a_closed_month_are_not_corrected` |
| RN-18 | `CloseMonthUseCase.execute` (primer día del mes siguiente) | — | `test_cu12_ext2_rejects_closing_before_first_day_of_next_month` |

## 5. Requisitos del núcleo ejecutable (alcance de implementación)

| Requisito | Dónde se cumple | Verificación |
| :--- | :--- | :--- |
| Tres casos de uso de punta a punta | `AssignShiftUseCase`, `ReserveMachineUseCase`, `CloseMonthUseCase`; rutas y pantallas | Sección 2; `test_end_to_end_shift_reservation_noshow_and_month_closure` |
| Invariantes en el constructor y atributos privados | `domain/entities.py`, `domain/value_objects.py` | FF-03; `test_timeslot_invariants_and_helpers`, `test_availability_and_money_and_tariff`, `test_coordinator_and_assistant_invariants`, `test_machine_state_conflict_and_reservation_early_checkin_and_shift_hours` |
| Nada de modelo anémico | Transiciones en `Reservation`, `Shift`, `Assistant`, `Machine`; reglas en los servicios de dominio | `test_reservation_lifecycle_and_no_show`, `test_shift_assignment_rules` |
| Dependencias externas como interfaces inyectadas | `domain/ports.py` (`Protocol`, incluido `UnitOfWork`); constructores en `use_cases.py` | FF-01, FF-02, FF-04 |
| Pruebas con dobles, no con base de datos | `in_memory_repos.py`, `fake_clock.py`, `notifications.py`, `directory.py` | Archivos `test_cu04_*`, `test_cu09_*`, `test_cu12_*` |
| Funciones de aptitud que fallan el build, cada una con su violación plantada | `fitness/checks.py`, `scripts/check.py` (FF-01 a FF-04) | `test_ff01_detects_layer_dependency_and_whitelist_violations`, `test_ff02_detects_domain_purity_and_alias_violations`, `test_ff03_detects_public_attribute_and_setattr_across_all_domain_files`, `test_ff04_detects_direct_repo_writes_in_web_routes`, `test_real_codebase_passes_all_fitness_checks` |
| README conciso y ejecutable | `README.md` (34 líneas) | Comandos probados en un entorno virtual nuevo (`--demo-clock` y modo reloj real) |
| Pantallas con criterios de UX/UI | `frontend/src/views/` | [Capítulo 14](14-diseno-ux-ui.md) |

## 6. Atributos de calidad y restricciones

| ID | Implementación | Archivo | Verificación |
| :--- | :--- | :--- | :--- |
| QA-01 Rendimiento | Índices por consulta; `statement_timeout`; `Cache-Control: no-store` en la API; bundle sin dependencias externas | `db/migrations/001_initial_schema.sql`, `infrastructure/postgres_repos.py`, `web/app.py` | `test_production_postgres_configuration`; medición indicativa en el capítulo 03 |
| QA-02 Disponibilidad | `HEALTHCHECK`; `restart: unless-stopped`; `depends_on: service_healthy`; vivacidad y preparación separadas; reconexión; `--wait` | `Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh`, `web/health.py`, `gunicorn.conf.py` | `test_liveness`, `test_readiness_ok_and_failure`, `test_readiness_reports_postgres_schema_version`, `test_reconnects_after_the_connection_is_killed`; job `docker` del CI |
| QA-03 Picos | Límites de CPU y memoria; gunicorn `gthread` con `backlog`; estado en la base para varias réplicas | `docker-compose.yml`, `gunicorn.conf.py`, `infrastructure/postgres_repos.py` (`PostgresClock`) | `test_workers_share_state_through_the_database`, `test_clock_is_shared_between_processes` |
| QA-04 Integridad | Restricciones `EXCLUDE`, índices únicos parciales, disparadores, `translate_db_error` | `db/migrations/002_overlap_constraints.sql`, `003_closed_month_immutability.sql` | `IntegrityConstraintTests` (3 pruebas); FF-02 |
| QA-05 Modificabilidad | `TariffPolicy` por vigencia; copia en el cierre | `domain/value_objects.py`, tabla `tariff_policies` | `test_tariff_policy_effective_date`, `test_cu12_pos2_applies_configurable_surcharge_for_1800_and_weekend_shifts`; FF-01 |
| QA-06 Usabilidad | `AssistantView` (botón de entrada y salida) | `frontend/src/views/AssistantView.tsx` | Recorridos a 390 px (capítulo 14) |
| QA-07 Auditabilidad | `MonthlyClosure`, `MonthlyPayrollLine` inmutables | `domain/entities.py`, migración 003 | `test_closed_month_is_immutable`; FF-03 |
| R-01 Contenedores Linux | Imagen multietapa, usuario 10001, compose | `Dockerfile`, `docker-compose.yml`, `compose.dev.yml`, `.dockerignore` | Job `docker` de `ci.yml` (build y `docker compose up --wait`) |
| R-02 PostgreSQL 14 | `postgres:14-alpine`, migraciones, adaptador psycopg 3 | `docker-compose.yml`, `db/migrations/`, `infrastructure/migrations.py`, `infrastructure/postgres_repos.py` | Job `postgres-integration` de `ci.yml`; `test_migrations_applied_once_and_recorded`, `test_edited_migration_is_detected`, `test_api_parity_with_sqlite` |
| R-03 Código abierto, sin nube externa | Dependencias libres fijadas; sin CDN; GitHub solo para CI/CD | `requirements.txt`, `frontend/package.json`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/dependabot.yml` | Revisión de licencias (capítulo 04) |
| Configuración por entorno | `Settings.from_env` | `web/config.py`, `.env.example` | `test_defaults_without_environment`, `test_production_postgres_configuration`, `test_invalid_values_fail_fast` |
| Versión única | `compulab.__version__` | `src/compulab/__init__.py`, `release.yml` | `test_version_is_semver`; el job `image` compara la etiqueta con la versión |
| Seguridad básica | Tokens Bearer firmados (`itsdangerous`), cabeceras, CSP solo `'self'` en producción, límite de cuerpo, booleanos JSON estrictos, endpoints de demo apagados por defecto en producción | `web/app.py`, `web/auth.py`, `web/routes.py` | `test_basic_security_headers_and_request_id`, `test_production_csp_cors_and_demo_endpoint_gate`, `test_production_defaults_disable_demo_endpoints_and_demo_staff`, `test_unauthenticated_protected_endpoints_return_401`, `test_impersonation_returns_403_authorization_error`, `test_oversized_body_returns_json_413`, `test_real_clock_rejects_clock_advance`, `test_assistant_accepted_override_must_be_a_json_boolean` |
| Migraciones bien formadas | Nombres `NNN_descripcion.sql`, sin duplicados (001 a 004) | `infrastructure/migrations.py`, `db/migrations/` | `test_repository_migrations_are_well_formed`, `test_invalid_and_duplicate_filenames_are_rejected` |

## 7. Pruebas que no aparecen arriba

| Prueba | Archivo | Qué verifica |
| :--- | :--- | :--- |
| `test_postgres_url_detection`, `test_redact_url_hides_password` | `test_platform.py` | Selección de backend y que la contraseña no llegue a los logs |
| `test_clock_can_be_set_to_exact_datetime` | `test_platform.py` | `iso_datetime` en `POST /api/clock/advance` |
| `test_uow_transaction_insert_fks_notifications_and_payroll_student_id` | `test_platform.py` | Transacciones `UnitOfWork`, claves foráneas SQLite, persistencia de notificaciones y `student_id` en planilla |
| `test_notifications_and_strict_insert_duplicate_rejection` | `test_postgres_repos.py` | Notificaciones persistentes en PostgreSQL (`004`) y rechazo de IDs duplicados en `INSERT` estricto (A3, A7) |
| `test_a7_notifications_scoped_and_persist_across_restarts` | `test_web_api.py` | Notificaciones filtradas por `persona_id` autenticado y persistentes entre reinicios (A7) |
| `test_c1_seed_false_and_real_clock_demo_staff_false` | `test_web_api.py` | Arranque limpio con `COMPULAB_SEED=false` y reloj real sin turnos demo salvo `COMPULAB_DEMO_STAFF=true` (C1) |
| `test_in_memory_insert_rejects_duplicate_id` | `test_use_cases.py` | Rechazo de IDs duplicados en `insert` de repositorios en memoria (A3) |
| `test_cors_preflight_and_headers_for_vite_origins`, `test_unmatched_api_route_returns_json_404_never_html`, `test_malformed_and_non_object_json_return_400` | `test_web_api.py` | Convenciones del [contrato de la API](../contracts/api-contract.md) |
| `test_spa_serving_with_and_without_dist_build` | `test_web_api.py` | Servido de la SPA |
| `test_sqlite_persistence_across_app_restarts` | `test_web_api.py` | Los datos sobreviven un reinicio con SQLite |
| `test_becas_csv_hours_have_two_decimals_and_no_exponent` | `test_cu12_close_month.py` | Las horas del CSV llevan dos decimales como máximo y nunca notación exponencial |
| `test_client_supplied_ids_never_overwrite_existing_records` | `test_web_api.py` | Un `shift_id` o `reservation_id` repetido responde 409 y no sobrescribe el registro |
| `test_coverage_schedule_skips_blocks_that_already_ended` | `test_web_api.py` | Con reloj real, los turnos de cobertura no se crean para bloques ya terminados ni pisan un turno `UNCOVERED` |
| `test_real_clock_seed_settles_past_demo_data_silently` | `test_web_api.py` | Con reloj real, los datos de demo ya pasados se asientan al crear la base sin enviar avisos |
| `test_coordinators_and_laboratories`, `test_assistants_keep_availability_order_and_decimal_cap`, `test_shifts_by_lab_day_and_iso_week` | `test_postgres_repos.py` | Ida y vuelta de cada repositorio en PostgreSQL |
