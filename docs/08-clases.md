# 08. Clases

El modelo vive en `src/compulab/domain/`. Todas las entidades y objetos de valor validan sus invariantes en el constructor (lanzan `InvariantViolationError`) y guardan su estado en atributos privados `self._*`, expuestos solo con propiedades de lectura. FF-03 verifica esto en cada build. Las transiciones de estado son métodos que revisan el estado actual antes de cambiarlo, así que no hay modelo anémico en las clases con reglas.

## 1. Objetos de valor y enumeraciones

```mermaid
classDiagram
    class TimeSlot {
        -date _day_date
        -time _start_time
        -time _end_time
        +start_datetime() datetime
        +end_datetime() datetime
        +duration_hours() Decimal
        +overlaps_with(other) bool
        +contains(other) bool
        +starts_at_or_after_18() bool
        +is_weekend() bool
        +iso_week() tuple
    }
    class AvailabilityBlock {
        -str _lab_id
        -int _weekday
        -time _start_time
        -time _end_time
        +covers(lab_id, slot) bool
    }
    class Money {
        -Decimal _amount
        -str _currency
        +add(other) Money
        +multiply(factor) Money
    }
    class TariffPolicy {
        -str _policy_id
        -date _effective_from
        -Money _rate_cat_a
        -Money _rate_cat_b
        -Decimal _surcharge_percent
        +rate_for(category) Money
        +surcharge_rate_for(category) Money
        +calculate_pay(hours, category, is_surcharge) Money
    }
    class AssistantCategory {
        <<enumeration>>
        CATEGORY_A
        CATEGORY_B
    }
    class AssistantStatus {
        <<enumeration>>
        ACTIVE
        RESIGNED
        DISMISSED
    }
    class ShiftStatus {
        <<enumeration>>
        SCHEDULED
        UNCOVERED
        COMPLETED
    }
    class ReservationStatus {
        <<enumeration>>
        ACTIVE
        CHECKED_IN
        RELEASED_NO_SHOW
        CANCELLED_BY_SYSTEM
        CANCELLED_BY_STUDENT
        COMPLETED
    }
    class MachineStatus {
        <<enumeration>>
        IN_SERVICE
        OUT_OF_SERVICE
    }
    class CoordinatorRole {
        <<enumeration>>
        SUPPORT_COORDINATOR
        LAB_COORDINATOR
    }
    TariffPolicy --> Money
    AvailabilityBlock ..> TimeSlot : covers
```

| Clase | Invariantes del constructor |
| :--- | :--- |
| `TimeSlot` | `day_date` es una fecha (no `datetime`); `end_time > start_time`. Un turno o reserva no cruza la medianoche. |
| `AvailabilityBlock` | `lab_id` no vacío; `weekday` entre 0 (lunes) y 6; `end_time > start_time`. |
| `Money` | Monto no negativo, redondeado a dos decimales (`ROUND_HALF_UP`); moneda no vacía. Solo suma montos de la misma moneda. |
| `TariffPolicy` | Ambas tarifas son `Money` de la misma moneda; `surcharge_percent >= 0`. |

## 2. Entidades

```mermaid
classDiagram
    class Coordinator {
        -str _coordinator_id
        -str _full_name
        -CoordinatorRole _role
        -str _assigned_lab_id
        -str _email
        +assert_can_manage_lab(lab_id)
    }
    class Laboratory {
        -str _lab_id
        -str _name
        -str _campus
        -int _total_machines
    }
    class Assistant {
        -str _assistant_id
        -str _student_id
        -str _full_name
        -AssistantCategory _category
        -Decimal _weekly_hours_cap
        -AssistantStatus _status
        -tuple _availability
        +assert_active()
        +is_available_for(lab_id, slot) bool
        +update_weekly_cap(new_cap)
        +resign()
        +dismiss()
    }
    class Shift {
        -str _shift_id
        -str _lab_id
        -str _assistant_id
        -TimeSlot _slot
        -ShiftStatus _status
        -bool _accepted_outside_availability
        +overlaps_with(other_slot) bool
        +duration_hours() Decimal
        +qualifies_for_surcharge() bool
        +mark_uncovered()
        +mark_completed()
    }
    class Machine {
        -str _machine_id
        -str _lab_id
        -str _code
        -MachineStatus _status
        +assert_in_service()
        +mark_out_of_service()
        +mark_repaired()
    }
    class Reservation {
        +MAX_DURATION_HOURS = 2
        +NO_SHOW_GRACE_MINUTES = 15
        -str _reservation_id
        -str _lab_id
        -str _machine_id
        -str _student_id
        -TimeSlot _slot
        -ReservationStatus _status
        -datetime _created_at
        +is_occupying() bool
        +counts_toward_weekly_limit() bool
        +check_in(now)
        +is_no_show(now) bool
        +release_no_show(now)
        +cancel_by_system()
        +cancel_by_student()
        +complete()
    }
    class AttendanceRecord {
        -str _record_id
        -str _shift_id
        -str _assistant_id
        -str _lab_id
        -datetime _check_in
        -datetime _check_out
        +is_closed() bool
        +close_attendance(check_out)
        +worked_hours() Decimal
        +qualifies_for_surcharge(shift) bool
        +iso_week() tuple
    }
    class MonthlyPayrollLine {
        -str _assistant_id
        -str _assistant_name
        -AssistantCategory _category
        -Decimal _regular_hours
        -Decimal _surcharge_hours
        -Decimal _unpaid_excess_hours
        -Money _base_rate
        -Money _surcharge_rate
        -Money _total_pay
        -str _student_id
    }
    class MonthlyClosure {
        -int _year
        -int _month
        -datetime _closed_at
        -str _closed_by
        -TariffPolicy _tariff_policy
        -tuple _lines
        -Money _total_payout
        -Decimal _total_excess_hours
        -str _export_reference
    }

    Coordinator "0..*" --> "0..1" Laboratory : coordina
    Laboratory "1" o-- "1..*" Machine
    Assistant "1" *-- "0..*" AvailabilityBlock
    Shift "0..*" --> "1" Laboratory
    Shift "0..*" --> "1" Assistant
    Reservation "0..*" --> "1" Machine
    AttendanceRecord "0..*" --> "1" Shift
    MonthlyClosure "1" *-- "0..*" MonthlyPayrollLine
    MonthlyClosure --> TariffPolicy : copia aplicada
```

Las relaciones entre entidades son por identificador (`lab_id`, `assistant_id`, `shift_id`), no por referencia de objeto. Así cada entidad se carga sola y los repositorios no arrastran grafos.

| Entidad | Invariantes y reglas que protege |
| :--- | :--- |
| `Coordinator` | Un `LAB_COORDINATOR` tiene `assigned_lab_id`; un `SUPPORT_COORDINATOR` no. `assert_can_manage_lab` implementa RN-06. |
| `Laboratory` | `total_machines` es entero positivo. |
| `Assistant` | `weekly_hours_cap > 0`; `availability` es una tupla de `AvailabilityBlock`. `resign` y `dismiss` solo desde `ACTIVE`. `assert_active` implementa RN-05. |
| `Shift` | Un solo `assistant_id` (RN-01). `mark_uncovered` y `mark_completed` solo desde `SCHEDULED`. `qualifies_for_surcharge` implementa RN-15. |
| `Machine` | `assert_in_service` implementa RN-14 al reservar. |
| `Reservation` | Duración máxima de 2 h (RN-11); `created_at` obligatorio. `check_in` solo desde `ACTIVE` y dentro de la tolerancia; `release_no_show` solo cuando `is_no_show(now)` (más de 15 minutos desde el inicio, RN-13); `cancel_by_student` solo desde `ACTIVE`; `cancel_by_system` desde `ACTIVE` o `CHECKED_IN`; `complete` solo desde `CHECKED_IN`. |
| `AttendanceRecord` | `check_out > check_in` si existe; no se cierra dos veces; `worked_hours` falla si sigue abierta. `qualifies_for_surcharge(shift)` delega en el turno y verifica que sea el suyo. |
| `MonthlyPayrollLine` | Horas no negativas; tarifas y total son `Money`. |
| `MonthlyClosure` | `year >= 2000`, `1 <= month <= 12`, líneas como tupla, `total_excess_hours >= 0`, `export_reference` no vacío. No tiene métodos que lo modifiquen (RN-17). |

## 3. Servicios, puertos y casos de uso

```mermaid
classDiagram
    class ShiftAssignmentDomainService {
        +assign_shift(...) Shift
    }
    class MachineReservationDomainService {
        +MAX_WEEKLY_RESERVATION_HOURS = 6
        +reserve_machine(...) Reservation
        -_is_lab_open_during(lab_id, slot, shifts) bool
    }
    class is_slot_covered {
        <<function>>
        is_slot_covered(lab_id, slot, shifts, statuses) bool
    }
    class PayrollConsolidationDomainService {
        +consolidate_month(...) tuple
        -_prior_week_hours(...) dict
    }
    class AssignShiftUseCase {
        +execute(AssignShiftCommand) AssignShiftResult
    }
    class ReserveMachineUseCase {
        +execute(ReserveMachineCommand) ReserveMachineResult
    }
    class ManageReservationUseCase {
        +check_in(CheckInReservationCommand) ManageReservationResult
        +cancel(CancelReservationCommand) ManageReservationResult
        +complete(CompleteReservationCommand) ManageReservationResult
    }
    class ReleaseNoShowReservationsUseCase {
        +execute() ReleaseNoShowResult
    }
    class MarkUncoveredShiftsUseCase {
        +COVERING_STATUSES = SCHEDULED, COMPLETED
        +execute() MarkUncoveredShiftsResult
        -_has_attendance(shift) bool
        -_notify_coordinators(shift, lab_name)
        -_cancel_uncovered_reservations(shift, lab_name) list
    }
    class ChangeMachineStatusUseCase {
        +EARLY_DUTY_MINUTES = 15
        +execute(ChangeMachineStatusCommand) ChangeMachineStatusResult
        +mark_out_of_service(ChangeMachineStatusCommand) ChangeMachineStatusResult
        +mark_repaired(ChangeMachineStatusCommand) ChangeMachineStatusResult
        -_is_on_duty(assistant_id, lab_id, now) bool
    }
    class RecordAttendanceUseCase {
        +check_in(CheckInCommand) RecordAttendanceResult
        +check_out(CheckOutCommand) RecordAttendanceResult
        +admin_close_open_record(AdminCloseAttendanceCommand) RecordAttendanceResult
    }
    class CloseMonthUseCase {
        +execute(CloseMonthCommand) CloseMonthResult
        -_load_shifts(records) dict
    }
    class UnitOfWork {
        <<interface>>
        +transaction() ContextManager
    }
    class ClockPort {
        <<interface>>
        +now() datetime
    }
    class NotificationPort {
        <<interface>>
        +notify(recipient_id, subject, body)
    }
    class BecasFileExportPort {
        <<interface>>
        +export_monthly_payroll(year, month, lines, total_payout) ExportedPayrollArtifact
    }
    class IdentityDirectoryPort {
        <<interface>>
        +get_student(student_id) StudentProfile
    }
    class ShiftRepository {
        <<interface>>
        +get_by_id(shift_id) Shift
        +list_by_lab_and_date(lab_id, day_date) list
        +list_by_assistant_and_week(assistant_id, iso_year, iso_week) list
        +list_scheduled_ended_by(moment) list
        +save(shift)
    }
    class ReservationRepository {
        <<interface>>
        +get_by_id(reservation_id) Reservation
        +list_by_machine_and_date(machine_id, day_date) list
        +list_by_student(student_id) list
        +list_active_before(cutoff) list
        +list_all() list
        +save(reservation)
    }

    AssignShiftUseCase --> ShiftAssignmentDomainService
    AssignShiftUseCase --> ShiftRepository
    AssignShiftUseCase --> NotificationPort
    AssignShiftUseCase --> ClockPort
    MachineReservationDomainService ..> is_slot_covered
    MarkUncoveredShiftsUseCase ..> is_slot_covered
    ReserveMachineUseCase --> MachineReservationDomainService
    ReserveMachineUseCase --> ReservationRepository
    ReserveMachineUseCase --> ShiftRepository
    ReserveMachineUseCase --> ClockPort
    ReserveMachineUseCase --> IdentityDirectoryPort
    ReleaseNoShowReservationsUseCase --> ReservationRepository
    ReleaseNoShowReservationsUseCase --> ClockPort
    MarkUncoveredShiftsUseCase --> ShiftRepository
    MarkUncoveredShiftsUseCase --> ReservationRepository
    MarkUncoveredShiftsUseCase --> NotificationPort
    MarkUncoveredShiftsUseCase --> ClockPort
    ChangeMachineStatusUseCase --> ReservationRepository
    ChangeMachineStatusUseCase --> ShiftRepository
    ChangeMachineStatusUseCase --> ClockPort
    ChangeMachineStatusUseCase --> NotificationPort
    RecordAttendanceUseCase --> ShiftRepository
    RecordAttendanceUseCase --> ClockPort
    CloseMonthUseCase --> PayrollConsolidationDomainService
    CloseMonthUseCase --> ShiftRepository
    CloseMonthUseCase --> BecasFileExportPort
    CloseMonthUseCase --> NotificationPort
    CloseMonthUseCase --> ClockPort
```

El diagrama muestra dos de los nueve repositorios; los demás (`CoordinatorRepository`, `LaboratoryRepository`, `AssistantRepository`, `MachineRepository`, `AttendanceRepository`, `TariffPolicyRepository`, `MonthlyClosureRepository`) siguen el mismo patrón `get_by_id`/`list_*`/`save` y están en `ports.py`.

Los servicios de dominio no tienen estado y no reciben puertos: el caso de uso les pasa la hora actual y las listas ya cargadas. Eso permite probarlos sin dobles.

### Excepciones

`DomainError` es la base. De ella heredan `InvariantViolationError`, `NotFoundError`, `AuthorizationError`, `OverlapError`, `WeeklyCapExceededError`, `AvailabilityRejectedError`, `InactiveAssistantError`, `LabClosedError`, `MachineUnavailableError`, `ReservationLimitError`, `MonthClosureError`, `AttendanceAlreadyOpenError` y `AttendanceTooShortError` (`exceptions.py`). `StateConflictError` hereda de `InvariantViolationError` y marca una operación que no se permite en el estado actual (por ejemplo, marcar entrada en un turno que ya no está `SCHEDULED`). La capa web las traduce a HTTP con `ERROR_MAPPING`: `InvariantViolationError` es 400, `StateConflictError` 409 con el mismo código `INVARIANT_VIOLATION` y `NotFoundError` 404.

### DTOs (`application/dtos.py`)

Comandos inmutables (`@dataclass(frozen=True)`): `AssignShiftCommand`, `ReserveMachineCommand`, `CheckInReservationCommand`, `CancelReservationCommand`, `CompleteReservationCommand`, `ChangeMachineStatusCommand`, `CheckInCommand`, `CheckOutCommand`, `AdminCloseAttendanceCommand`, `CloseMonthCommand`. Resultados: `AssignShiftResult`, `ReserveMachineResult`, `ManageReservationResult`, `ReleaseNoShowResult`, `MarkUncoveredShiftsResult`, `ChangeMachineStatusResult`, `RecordAttendanceResult`, `CloseMonthResult`. `ExportedPayrollArtifact` y `StudentProfile` están en `ports.py` porque los devuelven puertos. Los resultados de los casos de uso transportan entidades del dominio de forma interna hasta los serializadores del adaptador web (`serializers.py`), que las proyectan a DTOs JSON inmutables sobre HTTP.

## 4. Clases diseñadas, no programadas

Para los casos de uso que el enunciado pide diseñar pero no programar (CU-01, CU-02, CU-05). Siguen las mismas reglas: invariantes en el constructor y transiciones con métodos.

```mermaid
classDiagram
    class RecruitmentCall {
        -str _call_id
        -str _semester
        -bool _open
        +close()
    }
    class Application {
        -str _application_id
        -str _call_id
        -str _student_id
        -tuple _availability
        -ApplicationStatus _status
        +schedule_interview(interview)
        +admit(category, weekly_cap) Assistant
        +reject()
        +withdraw()
    }
    class Interview {
        -str _interviewer_id
        -datetime _held_at
        -str _result
    }
    class ShiftOffer {
        -str _offer_id
        -str _shift_id
        -str _offered_by
        -str _taken_by
        -ShiftOfferStatus _status
        +take(assistant_id, now)
        +approve(coordinator, shifts_in_week)
        +reject()
        +withdraw()
        +expire_if_due(now, shift_start)
        +expires_at(shift_start) datetime
    }
    RecruitmentCall "1" --> "0..*" Application
    Application "1" --> "0..1" Interview
    ShiftOffer --> Shift
```

| Clase | Reglas que protegería |
| :--- | :--- |
| `Application` | Una postulación por estudiante y convocatoria; `admit` exige entrevista registrada y crea el `Assistant` con categoría y tope. Un rechazo no impide postularse en otra convocatoria. |
| `ShiftOffer` | Solo el dueño del turno ofrece; solo asistentes activos del mismo laboratorio la toman; `approve` vuelve a llamar a las validaciones de traslape y tope de `ShiftAssignmentDomainService` para quien la toma (RN-07); `expires_at` es el inicio del turno menos 24 h (RN-08); `withdraw` solo mientras nadie la haya tomado. |
