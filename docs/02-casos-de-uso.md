# 02. Casos de uso

## 1. Diagrama general

```mermaid
flowchart LR
    Est["Estudiante"]
    Asis["Asistente"]
    CLab["Coordinador de laboratorio"]
    CSop["Coordinador de soporte"]
    Dir["Directorio institucional"]
    Becas["Oficina de Becas"]

    subgraph CompuLab
        CU01(["CU-01 Postularse"])
        CU02(["CU-02 Entrevistar y decidir"])
        CU03(["CU-03 Gestionar estado y tope"])
        CU04(["CU-04 Asignar turno"])
        CU05(["CU-05 Ofrecer y tomar turno"])
        CU06(["CU-06 Marcar entrada y salida"])
        CU07(["CU-07 Consultar cobertura semanal"])
        CU08(["CU-08 Marcar máquina fuera de servicio"])
        CU09(["CU-09 Reservar máquina"])
        CU10(["CU-10 Registrar llegada o liberar"])
        CU11(["CU-11 Ver reporte de uso"])
        CU12(["CU-12 Cerrar el mes"])
        CU13(["CU-13 Configurar tarifas"])
        CU14(["CU-14 Iniciar sesión"])
    end

    Est --> CU01
    Est --> CU09
    Est --> CU10
    Asis --> CU05
    Asis --> CU06
    Asis --> CU08
    Asis --> CU10
    CLab --> CU04
    CLab --> CU05
    CLab --> CU07
    CSop --> CU02
    CSop --> CU03
    CSop --> CU04
    CSop --> CU11
    CSop --> CU12
    CSop --> CU13
    CU14 --> Dir
    CU12 --> Becas
```

Todos los actores humanos usan CU-14 para entrar; se omitieron esas flechas para que el diagrama se lea.

## 2. Catálogo

| ID | Nombre | Actor principal | RF | Nivel de detalle | Estado |
| :--- | :--- | :--- | :--- | :--- | :--- |
| CU-01 | Postularse como asistente | Estudiante | RF-01 | Breve | Diseño |
| CU-02 | Entrevistar y decidir | Coordinador de soporte | RF-02 | Breve | Diseño |
| CU-03 | Gestionar estado y tope del asistente | Coordinador de soporte | RF-03, RF-04 | Breve | Dominio, sin pantalla |
| **CU-04** | **Asignar turno a un asistente** | Coordinador de laboratorio o de soporte | RF-05 | Completo con contrato | Programado |
| CU-05 | Ofrecer, tomar y aprobar un cambio de turno | Asistente, coordinador de laboratorio | RF-06 | Breve | Diseño |
| CU-06 | Marcar entrada y salida | Asistente | RF-07 | Breve | Programado |
| CU-07 | Consultar turnos sin asignar o sin cubrir | Coordinador de laboratorio | RF-08, RF-09 | Breve | Parcial (turnos no cubiertos programados) |
| CU-08 | Marcar máquina fuera de servicio o reparada | Asistente | RF-10 | Breve | Programado |
| **CU-09** | **Reservar una máquina** | Estudiante | RF-11, RF-12 | Completo con contrato | Programado |
| CU-10 | Registrar llegada o liberar por ausencia | Asistente, reloj | RF-12 | Breve | Programado |
| CU-11 | Ver reporte de uso por laboratorio y semana | Coordinador de soporte | RF-13 | Breve | Parcial |
| **CU-12** | **Cerrar el mes y generar el archivo de Becas** | Coordinador de soporte | RF-14, RF-15 | Completo con contrato | Programado |
| CU-13 | Configurar tarifas y recargo | Coordinador de soporte | RF-16 | Breve | Datos, sin pantalla |
| CU-14 | Iniciar sesión | Todos | RF-17 | Breve | Demo |

## 3. CU-04 Asignar turno a un asistente

**Actor principal:** coordinador de laboratorio (o coordinador de soporte, que puede hacerlo en cualquier laboratorio).
**Interesados:** el asistente (quiere turnos dentro de su disponibilidad y su tope), Becas (que no se pase el tope), los estudiantes (que el laboratorio abra).
**Código:** `AssignShiftUseCase.execute` en `src/compulab/application/use_cases.py`, reglas en `ShiftAssignmentDomainService.assign_shift` (`src/compulab/domain/services.py`). Endpoint `POST /api/shifts/assign`.

### Flujo básico

1. El coordinador elige laboratorio, día, hora de inicio, hora de fin y asistente. Si el bloque está fuera de la disponibilidad declarada, indica que el asistente lo aceptó.
2. El sistema carga el coordinador, el laboratorio y el asistente, lee la hora actual del `ClockPort` y verifica que el turno no empiece en el pasado. Después carga los turnos del laboratorio en ese día y los del asistente en esa semana ISO.
3. El sistema verifica que el coordinador pueda administrar ese laboratorio.
4. Verifica que el asistente esté activo.
5. Verifica que el laboratorio no tenga otro turno programado que se traslape.
6. Verifica que el asistente no tenga otro turno programado que se traslape, en cualquier laboratorio.
7. Suma las horas programadas y completadas del asistente en la semana y verifica que, con el nuevo turno, no pase su tope.
8. Verifica que el bloque esté dentro de un bloque de disponibilidad declarado para ese laboratorio y día, o que el asistente lo haya aceptado.
9. Crea el turno en estado `SCHEDULED`, lo guarda y avisa al asistente.

**Variante del paso 3:** si quien asigna es el coordinador de soporte, el permiso se cumple para cualquier laboratorio de cualquier campus.

### Contrato de la operación `asignarTurno`

**Operación:** `AssignShiftUseCase.execute(AssignShiftCommand(shift_id, coordinator_id, lab_id, assistant_id, day_date, start_time, end_time, assistant_accepted_override))`

**Precondiciones**

- Existen el coordinador, el laboratorio y el asistente indicados.
- `end_time > start_time` en el mismo día (lo exige `TimeSlot`).

**Poscondiciones**

| ID | Poscondición | Prueba |
| :--- | :--- | :--- |
| CU04-POS-1 | Se creó y guardó un `Shift` en estado `SCHEDULED` con un único asistente, en el laboratorio y franja pedidos. El asistente recibió un aviso. | `test_cu04_pos1_creates_and_persists_scheduled_shift_with_single_assistant` |
| CU04-POS-2 | Las horas del asistente en esa semana ISO aumentaron en la duración del turno sin pasar `weekly_hours_cap` (llegar justo al tope es válido). | `test_cu04_pos2_increments_weekly_hours_within_becas_cap` |
| CU04-POS-3 | Si el bloque estaba fuera de la disponibilidad y el asistente lo aceptó, el turno queda con `accepted_outside_availability = True`. | `test_cu04_pos3_allows_outside_availability_when_assistant_accepts_override` |

La variante del coordinador de soporte se prueba en `test_cu04_support_coordinator_can_assign_shifts_across_both_campuses`.

**Extensiones.** En todas, no se guarda ningún turno.

| ID | Condición | Excepción | HTTP | Prueba |
| :--- | :--- | :--- | :--- | :--- |
| CU04-EXT-1 | Un coordinador de laboratorio intenta asignar en otro laboratorio. | `AuthorizationError` | 403 `AUTHORIZATION_ERROR` | `test_cu04_ext1_rejects_lab_coordinator_managing_another_lab` |
| CU04-EXT-2 | El asistente renunció o fue dado de baja. | `InactiveAssistantError` | 409 `INACTIVE_ASSISTANT` | `test_cu04_ext2_rejects_inactive_resigned_or_dismissed_assistant` |
| CU04-EXT-3 | El turno se traslapa con otro del mismo asistente, aunque sea en otro laboratorio o campus. | `OverlapError` | 409 `OVERLAP_ERROR` | `test_cu04_ext3_rejects_assistant_overlap_across_different_labs_and_campuses` |
| CU04-EXT-4 | Con el nuevo turno el asistente pasa su tope semanal. | `WeeklyCapExceededError` | 409 `WEEKLY_CAP_EXCEEDED` | `test_cu04_ext4_rejects_shift_exceeding_weekly_becas_cap` |
| CU04-EXT-5 | El bloque está fuera de la disponibilidad declarada y el asistente no lo aceptó. | `AvailabilityRejectedError` | 409 `AVAILABILITY_REJECTED` | `test_cu04_ext5_rejects_undeclared_availability_without_assistant_override` |
| CU04-EXT-6 | El laboratorio ya tiene un turno programado que se traslapa (otro asistente). | `OverlapError` | 409 `OVERLAP_ERROR` | `test_cu04_ext6_rejects_overlapping_shift_already_scheduled_in_same_lab` |
| CU04-EXT-7 | El turno empieza antes de la hora actual (uno que empieza justo ahora sí se acepta). | `InvariantViolationError` | 400 `INVARIANT_VIOLATION` | `test_cu04_ext7_rejects_shift_in_the_past` |

Si el coordinador, el laboratorio o el asistente no existen, el caso de uso lanza `InvariantViolationError` (400). En PostgreSQL, la restricción `ex_shifts_assistant_no_overlap` repite la regla de CU04-EXT-3 por si dos solicitudes simultáneas pasan la validación del dominio ([capítulo 15](15-diseno-bd.md)).

## 4. CU-09 Reservar una máquina

**Actor principal:** estudiante.
**Interesados:** otros estudiantes (que las máquinas no queden bloqueadas), el asistente de turno.
**Código:** `ReserveMachineUseCase.execute`, reglas en `MachineReservationDomainService.reserve_machine`; liberación por ausencia en `ReleaseNoShowReservationsUseCase.execute`. Endpoint `POST /api/reservations`. La liberación es automática: `settle_expired_reservations` (`src/compulab/web/seed.py`) ejecuta `ReleaseNoShowReservationsUseCase` al arrancar, en cada `GET /api/state` y antes de reservar, de cambiar el estado de una máquina, de marcar asistencia o de cerrar el mes. `POST /api/reservations/release-noshows` sigue disponible para forzar el barrido.

### Flujo básico

1. El estudiante elige laboratorio, día, franja y máquina.
2. El sistema verifica en el directorio que el estudiante esté activo.
3. Carga el laboratorio, la máquina, los turnos del laboratorio en ese día, las reservas de la máquina en ese día y las reservas del estudiante. Lee la hora actual del `ClockPort`.
4. Verifica que la franja no empiece en el pasado.
5. Verifica que la máquina sea de ese laboratorio y esté en servicio.
6. Verifica que los turnos programados del laboratorio cubran toda la franja, aunque sea con varios turnos seguidos.
7. Verifica que la máquina no tenga otra reserva que la ocupe en esa franja.
8. Verifica que el estudiante no tenga otra reserva activa.
9. Verifica que, con esta reserva, el estudiante no pase de seis horas en la semana ISO.
10. Crea la reserva en estado `ACTIVE` (el constructor rechaza más de dos horas), la guarda y le confirma al estudiante.
11. Si pasan más de 15 minutos desde el inicio sin que se registre la llegada, el sistema la pasa a `RELEASED_NO_SHOW`, la máquina vuelve a estar disponible y se avisa al estudiante.

### Contrato de la operación `reservarMaquina`

**Operación:** `ReserveMachineUseCase.execute(ReserveMachineCommand(reservation_id, lab_id, machine_id, student_id, day_date, start_time, end_time))`

**Precondiciones**

- El estudiante existe en el directorio institucional y está activo.
- Existen el laboratorio y la máquina.
- `end_time > start_time` en el mismo día.

**Poscondiciones**

| ID | Poscondición | Prueba |
| :--- | :--- | :--- |
| CU09-POS-1 | Se creó y guardó una `Reservation` en estado `ACTIVE`, con `created_at` igual a la hora del reloj, dentro de un turno que cubre la franja. Se avisó al estudiante. | `test_cu09_pos1_creates_active_reservation_inside_covering_shift` |
| CU09-POS-1b | La franja también es válida si la cubren varios turnos seguidos sin hueco (08:00–12:00 y 12:00–14:00 permiten 11:00–13:00). | `test_cu09_pos1b_accepts_slot_covered_by_contiguous_shifts` |
| CU09-POS-2 | La máquina queda ocupada en la franja y las horas semanales del estudiante aumentan hasta, como máximo, seis. | `test_cu09_pos2_occupies_machine_and_accumulates_weekly_hours_up_to_6h` |
| CU09-POS-3 | Una reserva sin llegada pasa a `RELEASED_NO_SHOW` cuando han pasado más de 15 minutos desde el inicio (a los 15 exactos todavía no). Deja de ocupar la máquina, no cuenta para las seis horas y otra persona puede reservar el resto de la franja. | `test_cu09_pos3_releases_noshow_reservation_after_15_minutes` |

**Extensiones.** En todas, no se guarda ninguna reserva.

| ID | Condición | Excepción | HTTP | Prueba |
| :--- | :--- | :--- | :--- | :--- |
| CU09-EXT-1 | La máquina está fuera de servicio, o no es de ese laboratorio. | `MachineUnavailableError` / `InvariantViolationError` | 409 `MACHINE_UNAVAILABLE` / 400 `INVARIANT_VIOLATION` | `test_cu09_ext1_rejects_out_of_service_or_wrong_lab_machine` |
| CU09-EXT-2 | El laboratorio está cerrado en la franja: no hay turno, el turno la cubre solo en parte, hay un hueco entre turnos o uno de los turnos no está `SCHEDULED`. | `LabClosedError` | 409 `LAB_CLOSED` | `test_cu09_ext2_rejects_reservation_when_lab_is_closed_or_shift_partial` |
| CU09-EXT-3 | La franja dura más de dos horas. | `InvariantViolationError` | 400 `INVARIANT_VIOLATION` | `test_cu09_ext3_rejects_reservation_longer_than_2_hours` |
| CU09-EXT-4 | El estudiante ya tiene una reserva activa o con llegada registrada, aunque sea en otra máquina u otro día. | `ReservationLimitError` | 409 `RESERVATION_LIMIT` | `test_cu09_ext4_rejects_second_simultaneous_active_reservation_for_student` |
| CU09-EXT-5 | Con esta reserva el estudiante pasaría de seis horas en la semana. | `ReservationLimitError` | 409 `RESERVATION_LIMIT` | `test_cu09_ext5_rejects_exceeding_6_weekly_reserved_hours` |
| CU09-EXT-6 | La máquina ya tiene una reserva que la ocupa en una franja traslapada. | `OverlapError` | 409 `OVERLAP_ERROR` | `test_cu09_ext6_rejects_overlapping_reservation_on_same_machine` |
| CU09-EXT-7 | La franja empieza antes de la hora actual. | `InvariantViolationError` | 400 `INVARIANT_VIOLATION` | `test_cu09_ext7_rejects_reservation_in_the_past` |

En PostgreSQL, `ex_reservations_machine_no_overlap` y `uq_reservations_one_occupying_per_student` repiten CU09-EXT-6 y CU09-EXT-4, y `ck_reservations_max_two_hours` repite CU09-EXT-3.

## 5. CU-12 Cerrar el mes y generar el archivo de Becas

**Actor principal:** coordinador de soporte.
**Interesados:** asistentes (que se les pague lo trabajado), Becas (archivo correcto y sin horas sobre el tope), Planilla.
**Código:** `CloseMonthUseCase.execute`, cálculo en `PayrollConsolidationDomainService.consolidate_month`, archivo en `CsvBecasFileExporter.export_monthly_payroll`. Endpoints `POST /api/payroll/close` y `GET /api/payroll/export`.

### Flujo básico

1. El coordinador de soporte pide cerrar el mes `(year, month)`.
2. El sistema verifica que tenga el rol `SUPPORT_COORDINATOR`.
3. Verifica que la fecha del reloj sea igual o posterior al primer día del mes siguiente.
4. Verifica que el mes no esté cerrado.
5. Busca la `TariffPolicy` vigente al primer día del mes.
6. Carga las marcas del mes, los asistentes y el turno programado de cada marca.
7. Carga las marcas del mes anterior que caen en semanas ISO que continúan en este mes.
8. Por cada asistente y semana: descuenta del tope las horas del mes anterior en esa semana; recorre sus marcas en orden y paga horas hasta agotar el tope; el resto va a `unpaid_excess_hours`. Las horas pagadas van a `surcharge_hours` si el turno empezaba a las 18:00 o después o en fin de semana, y a `regular_hours` si no.
9. Calcula el monto por línea con la tarifa de la categoría y el recargo.
10. Genera el CSV, crea el `MonthlyClosure` con una copia de la tarifa aplicada y lo guarda.
11. Si hubo horas sobre el tope, avisa a los coordinadores de soporte con el detalle por asistente. Siempre avisa que el mes quedó cerrado.

### Contrato de la operación `cerrarMes`

**Operación:** `CloseMonthUseCase.execute(CloseMonthCommand(year, month, coordinator_id))`

**Precondiciones**

- `1 <= month <= 12` y `year >= 2000`.
- El coordinador existe y tiene rol `SUPPORT_COORDINATOR`. Si no, `AuthorizationError` (403): ver CU12-EXT-6; la API lo prueba también en `test_payroll_close_and_export` de `tests/test_web_api.py`.

**Poscondiciones**

| ID | Poscondición | Prueba |
| :--- | :--- | :--- |
| CU12-POS-1 | Existe un `MonthlyClosure` único para `(year, month)`, calculado con las horas reales de las marcas (entrada a salida), no con las del horario. | `test_cu12_pos1_closes_month_using_actual_attendance_not_scheduled_hours` |
| CU12-POS-2 | Las horas de turnos que empiezan a las 18:00 o después, o en sábado o domingo, se pagan con el recargo de la tarifa vigente. | `test_cu12_pos2_applies_configurable_surcharge_for_1800_and_weekend_shifts` |
| CU12-POS-2b | El recargo depende del inicio programado del turno, no de la hora de entrada: entrar a las 17:45 a un turno de 18:00 lleva recargo; entrar a las 18:15 a un turno de 17:00, no. | `test_cu12_pos2b_surcharge_follows_shift_start_not_check_in` |
| CU12-POS-3 | Las horas sobre el tope semanal quedan en `unpaid_excess_hours`, no se pagan, suman a `total_excess_hours` y se avisa al coordinador de soporte. | `test_cu12_pos3_excludes_weekly_excess_hours_from_pay_and_notifies_support_coord` |
| CU12-POS-3b | En una semana que cruza de mes, las horas del mes anterior consumen primero el tope; solo se paga el remanente con las marcas del mes que se cierra. | `test_cu12_pos3b_weekly_cap_spans_month_boundary` |
| CU12-POS-3c | Al cerrar enero, las horas de diciembre del año anterior en la misma semana ISO también cuentan. | `test_cu12_pos3c_weekly_cap_spans_year_boundary_when_closing_january` |
| CU12-POS-4 | Se generó el CSV para Becas (`becas_payroll_YYYY_MM.csv`) con una línea por asistente, la fila `TOTAL` y la misma referencia que guarda el cierre. | `test_cu12_pos4_exports_becas_csv_artifact_with_consolidated_totals` |

**Extensiones.** En todas, no se guarda ningún cierre.

| ID | Condición | Excepción | HTTP | Prueba |
| :--- | :--- | :--- | :--- | :--- |
| CU12-EXT-1 | El mes ya está cerrado. | `MonthClosureError` | 409 `MONTH_CLOSURE_ERROR` | `test_cu12_ext1_rejects_reclosing_already_closed_month` |
| CU12-EXT-2 | Todavía no es el primer día del mes siguiente. | `MonthClosureError` | 409 `MONTH_CLOSURE_ERROR` | `test_cu12_ext2_rejects_closing_before_first_day_of_next_month` |
| CU12-EXT-3 | No hay tarifa vigente para el mes. | `MonthClosureError` | 409 `MONTH_CLOSURE_ERROR` | `test_cu12_ext3_rejects_closing_when_no_tariff_policy_exists` |
| CU12-EXT-4 | Hay una marca del mes sin salida (también si es del mes anterior en una semana compartida). | `MonthClosureError` | 409 `MONTH_CLOSURE_ERROR` | `test_cu12_ext4_rejects_closing_when_open_attendance_record_exists` |
| CU12-EXT-5 | Una marca apunta a un turno que no existe, así que no se puede saber si lleva recargo. No se envía ningún aviso. | `MonthClosureError` | 409 `MONTH_CLOSURE_ERROR` | `test_cu12_ext5_rejects_closing_when_attendance_shift_is_missing` |
| CU12-EXT-6 | Quien pide el cierre no es coordinador de soporte (por ejemplo, un coordinador de laboratorio). No se envía ningún aviso. | `AuthorizationError` | 403 `AUTHORIZATION_ERROR` | `test_cu12_ext6_rejects_closing_by_non_support_coordinator` |

En PostgreSQL, los disparadores de `003_closed_month_immutability.sql` impiden modificar un cierre, sus líneas o los turnos y marcas de un mes cerrado (RN-17).

## 6. Casos de uso en formato breve

| ID | Resumen |
| :--- | :--- |
| CU-01 | El estudiante se postula a la convocatoria abierta con sus bloques de disponibilidad (`AvailabilityBlock`: laboratorio, día, inicio, fin). Una postulación por convocatoria. Un rechazado puede volver a postularse el semestre siguiente. |
| CU-02 | El coordinador de soporte cita a entrevista y registra quién la hizo, cuándo y el resultado. Si admite, crea el `Assistant` en estado `ACTIVE` con categoría A o B y tope semanal; si rechaza, la postulación se cierra. |
| CU-03 | El coordinador de soporte corrige el tope (`update_weekly_cap`) o da de baja (`dismiss`); el asistente puede renunciar (`resign`). Sus turnos futuros pasan a `UNCOVERED` y se avisa al coordinador del laboratorio. |
| CU-05 | El asistente ofrece un turno suyo. La oferta la ven los asistentes del mismo laboratorio; el primero que la toma queda pendiente de aprobación. Al aprobar se repiten las validaciones de traslape y tope de CU-04. La oferta vence 24 h antes del inicio del turno y el turno vuelve a quien lo ofreció. Quien ofreció puede retirarla mientras nadie la tome. |
| CU-06 | El asistente marca entrada en un turno suyo que siga `SCHEDULED` y luego salida, con la hora del `ClockPort`. No puede tener dos marcas abiertas (`AttendanceAlreadyOpenError`); la salida debe ser al menos un minuto después de la entrada (`AttendanceTooShortError`). **Extensiones de validación:** la entrada se rechaza fuera de la ventana `[inicio - 15 min, fin)` del turno (`StateConflictError`, HTTP 409) y se rechaza si el asistente está inactivo, renunció o fue dado de baja (`InactiveAssistantError`, HTTP 409). **Cierre administrativo de marca abierta:** si un asistente olvida marcar salida, un coordinador que administre el laboratorio (o el coordinador de soporte) puede cerrar la marca abierta mediante `POST /api/attendance/admin-close` (`RecordAttendanceUseCase.admin_close_open_record`), indicando hora de salida y un motivo obligatorio; el sistema registra el cierre y envía notificaciones de auditoría al asistente y a la Coordinación de Soporte para que el cierre mensual nunca quede bloqueado de forma permanente. Implementado en `RecordAttendanceUseCase` (`check_in`, `check_out`, `admin_close_open_record`), `POST /api/attendance/mark` y `POST /api/attendance/admin-close`. |
| CU-07 | El coordinador consulta una semana: turnos sin asignar y turnos que terminaron sin marca. Un turno que termina sin marca pasa a `UNCOVERED`, se avisa al coordinador del laboratorio y al de soporte, y se cancelan (`CANCELLED_BY_SYSTEM`) con aviso las reservas `ACTIVE` de esa franja que no quedan cubiertas por otro turno. Programada la detección: `MarkUncoveredShiftsUseCase`, que corre en cada lectura de `GET /api/state` (pruebas en `tests/test_uncovered_shifts.py`); un turno con marca o `COMPLETED` no cambia. El listado de turnos sin asignar sigue en diseño. |
| CU-08 | Solo el asistente de turno en ese laboratorio (con una marca abierta ahí, o con un turno `SCHEDULED` ahí desde 15 minutos antes de su inicio hasta su fin) marca una máquina fuera de servicio: se cancelan (`CANCELLED_BY_SYSTEM`) las reservas pendientes de esa máquina (`ACTIVE` y sin terminar, incluidas las que están dentro de los 15 minutos de tolerancia) y se avisa a cada estudiante. Las reservas con llegada registrada (`CHECKED_IN`) no se tocan. La reparación la registra ese asistente o un coordinador que administre el laboratorio, y la máquina vuelve a `IN_SERVICE`. Cualquier otro actor recibe `AuthorizationError` (403). Implementado en `ChangeMachineStatusUseCase` y `POST /api/machines/toggle-status`. |
| CU-10 | El asistente de turno en ese laboratorio (o un coordinador que administre el laboratorio) registra la llegada del estudiante (`CHECKED_IN`) mediante `ManageReservationUseCase.check_in` (`POST /api/reservations/checkin`), o el estudiante cancela (`CANCELLED_BY_STUDENT`). **Extensiones de validación:** el registro de llegada se rechaza antes de `inicio - 15 min` de la reserva (`StateConflictError`, HTTP 409) y está restringido estrictamente al asistente en turno de ese laboratorio o a un coordinador con permiso sobre el laboratorio (`AuthorizationError`, HTTP 403). Pasados 15 minutos sin llegada, la reserva se libera (ver CU09-POS-3); si el turno que la cubría nunca tuvo marca de asistencia, se cancela por sistema sin culpar al estudiante. Al terminar la franja, una reserva con llegada pasa a `COMPLETED`. |
| CU-11 | El coordinador de soporte ve por laboratorio y semana cuántas máquinas estuvieron fuera de servicio y cuántas horas se usaron las demás. |
| CU-13 | El coordinador de soporte registra una nueva `TariffPolicy` (tarifa A, tarifa B, porcentaje de recargo, vigente desde). Los cierres ya hechos conservan la tarifa con la que se calcularon. |
| CU-14 | El usuario entra con su identificador institucional. En la demo, `POST /api/auth/login` verifica una contraseña local; en producción el adaptador consultaría el directorio institucional. |
