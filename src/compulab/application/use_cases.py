"""Application use cases orchestrating domain services and ports."""

from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from compulab.domain.entities import (
    Assistant,
    AttendanceRecord,
    Machine,
    MonthlyClosure,
    Reservation,
    Shift,
)
from compulab.domain.exceptions import (
    AttendanceAlreadyOpenError,
    AttendanceTooShortError,
    AuthorizationError,
    InvariantViolationError,
    MonthClosureError,
    NotFoundError,
    StateConflictError,
)
from compulab.domain.ports import (
    AssistantRepository,
    AttendanceRepository,
    BecasFileExportPort,
    ClockPort,
    CoordinatorRepository,
    IdentityDirectoryPort,
    LaboratoryRepository,
    MachineRepository,
    MonthlyClosureRepository,
    NoOpUnitOfWork,
    NotificationPort,
    ReservationRepository,
    ShiftRepository,
    TariffPolicyRepository,
    UnitOfWork,
)
from compulab.domain.services import (
    MachineReservationDomainService,
    PayrollConsolidationDomainService,
    ShiftAssignmentDomainService,
    is_slot_covered,
)
from compulab.domain.value_objects import (
    AssistantStatus,
    CoordinatorRole,
    MachineStatus,
    ReservationStatus,
    ShiftStatus,
    TimeSlot,
)

from .dtos import (
    AdminCloseAttendanceCommand,
    AssignShiftCommand,
    AssignShiftResult,
    CancelReservationCommand,
    ChangeMachineStatusCommand,
    ChangeMachineStatusResult,
    CheckInCommand,
    CheckInReservationCommand,
    CheckOutCommand,
    CloseMonthCommand,
    CloseMonthResult,
    CompleteReservationCommand,
    ManageReservationResult,
    MarkUncoveredShiftsResult,
    RecordAttendanceResult,
    ReleaseNoShowResult,
    ReserveMachineCommand,
    ReserveMachineResult,
)


def _insert_or_save(repo: object, entity: object) -> None:
    """Use repo.insert when available to prevent silent overwrites, else repo.save."""
    insert = getattr(repo, "insert", None)
    if callable(insert):
        insert(entity)
    else:
        repo.save(entity)  # type: ignore[attr-defined]


def _describe_slot(slot: TimeSlot) -> str:
    """Human-readable slot for notification texts, e.g. '2026-11-01, de 08:00 a 12:00'."""
    return (
        f"{slot.day_date.isoformat()}, de {slot.start_time.strftime('%H:%M')} "
        f"a {slot.end_time.strftime('%H:%M')}"
    )


def _format_hours(hours: Decimal) -> str:
    """Hours for notification texts: at most two decimals, never exponent notation."""
    return format(hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize(), "f")


class AssignShiftUseCase:
    """CU-04: Assign an assistant to a laboratory shift.

    The slot must not start before ClockPort.now() (EXT-7). Historic shifts of the
    demo data are created by the seed through the repositories, not through here.
    """

    def __init__(
        self,
        coordinator_repo: CoordinatorRepository,
        lab_repo: LaboratoryRepository,
        assistant_repo: AssistantRepository,
        shift_repo: ShiftRepository,
        clock_port: ClockPort,
        notification_port: NotificationPort | None = None,
        domain_service: ShiftAssignmentDomainService | None = None,
    ) -> None:
        self._coordinator_repo = coordinator_repo
        self._lab_repo = lab_repo
        self._assistant_repo = assistant_repo
        self._shift_repo = shift_repo
        self._clock_port = clock_port
        self._notification_port = notification_port
        self._domain_service = domain_service or ShiftAssignmentDomainService()

    def execute(self, command: AssignShiftCommand) -> AssignShiftResult:
        """Validate and persist a new shift assignment."""
        coordinator = self._coordinator_repo.get_by_id(command.coordinator_id)
        if coordinator is None:
            raise InvariantViolationError(f"Coordinator {command.coordinator_id} was not found.")

        lab = self._lab_repo.get_by_id(command.lab_id)
        if lab is None:
            raise InvariantViolationError(f"Laboratory {command.lab_id} was not found.")

        assistant = self._assistant_repo.get_by_id(command.assistant_id)
        if assistant is None:
            raise InvariantViolationError(f"Assistant {command.assistant_id} was not found.")

        slot = TimeSlot(command.day_date, command.start_time, command.end_time)
        now = self._clock_port.now()
        if slot.start_datetime() < now:
            # A schedule is planned ahead: a shift that already started cannot be covered
            # (it would only turn UNCOVERED) and would rewrite history.
            raise InvariantViolationError(
                f"Cannot assign a shift starting {slot.start_datetime().strftime('%Y-%m-%d %H:%M')}, "
                f"before the current time ({now.strftime('%Y-%m-%d %H:%M')})."
            )
        iso_year, iso_week = slot.iso_week()
        lab_shifts_on_day = self._shift_repo.list_by_lab_and_date(lab.lab_id, slot.day_date)
        assistant_shifts_in_week = self._shift_repo.list_by_assistant_and_week(
            assistant.assistant_id, iso_year, iso_week
        )

        shift = self._domain_service.assign_shift(
            coordinator=coordinator,
            lab=lab,
            assistant=assistant,
            slot=slot,
            lab_shifts_on_day=lab_shifts_on_day,
            assistant_shifts_in_week=assistant_shifts_in_week,
            shift_id=command.shift_id,
            assistant_accepted_override=command.assistant_accepted_override,
        )
        _insert_or_save(self._shift_repo, shift)

        if self._notification_port is not None:
            self._notification_port.notify(
                recipient_id=assistant.assistant_id,
                subject="Nuevo turno asignado",
                body=(
                    f"Se le asignó el turno {shift.shift_id} en {lab.name} el "
                    f"{_describe_slot(slot)}."
                ),
            )

        return AssignShiftResult(shift=shift)


class ReserveMachineUseCase:
    """CU-09: Reserve a laboratory workstation for a student."""

    def __init__(
        self,
        lab_repo: LaboratoryRepository,
        machine_repo: MachineRepository,
        shift_repo: ShiftRepository,
        reservation_repo: ReservationRepository,
        clock_port: ClockPort,
        identity_directory: IdentityDirectoryPort | None = None,
        notification_port: NotificationPort | None = None,
        domain_service: MachineReservationDomainService | None = None,
    ) -> None:
        self._lab_repo = lab_repo
        self._machine_repo = machine_repo
        self._shift_repo = shift_repo
        self._reservation_repo = reservation_repo
        self._clock_port = clock_port
        self._identity_directory = identity_directory
        self._notification_port = notification_port
        self._domain_service = domain_service or MachineReservationDomainService()

    def execute(self, command: ReserveMachineCommand) -> ReserveMachineResult:
        """Validate rules and persist a new student machine reservation."""
        if self._identity_directory is not None:
            profile = self._identity_directory.get_student(command.student_id)
            if profile is None or not profile.active:
                raise InvariantViolationError(
                    f"Student {command.student_id} is not an active institutional student."
                )

        lab = self._lab_repo.get_by_id(command.lab_id)
        if lab is None:
            raise InvariantViolationError(f"Laboratory {command.lab_id} was not found.")

        machine = self._machine_repo.get_by_id(command.machine_id)
        if machine is None:
            raise InvariantViolationError(f"Machine {command.machine_id} was not found.")

        slot = TimeSlot(command.day_date, command.start_time, command.end_time)
        now = self._clock_port.now()

        lab_shifts_on_day = self._shift_repo.list_by_lab_and_date(lab.lab_id, slot.day_date)
        machine_reservations_on_day = self._reservation_repo.list_by_machine_and_date(
            machine.machine_id, slot.day_date
        )
        student_reservations = self._reservation_repo.list_by_student(command.student_id)

        reservation = self._domain_service.reserve_machine(
            reservation_id=command.reservation_id,
            lab=lab,
            machine=machine,
            student_id=command.student_id,
            slot=slot,
            now=now,
            lab_shifts_on_day=lab_shifts_on_day,
            machine_reservations_on_day=machine_reservations_on_day,
            student_reservations=student_reservations,
        )
        _insert_or_save(self._reservation_repo, reservation)

        if self._notification_port is not None:
            self._notification_port.notify(
                recipient_id=command.student_id,
                subject="Reserva confirmada",
                body=(
                    f"Su reserva {reservation.reservation_id} quedó confirmada: equipo "
                    f"{machine.code} en {lab.name}, el {_describe_slot(slot)}."
                ),
            )

        return ReserveMachineResult(reservation=reservation)


class ManageReservationUseCase:
    """Lifecycle transitions (check-in, cancel, complete) with actor authorization."""

    EARLY_DUTY_MINUTES = 15

    def __init__(
        self,
        reservation_repo: ReservationRepository,
        shift_repo: ShiftRepository,
        attendance_repo: AttendanceRepository,
        assistant_repo: AssistantRepository,
        coordinator_repo: CoordinatorRepository,
        clock_port: ClockPort,
        uow: UnitOfWork | None = None,
    ) -> None:
        self._reservation_repo = reservation_repo
        self._shift_repo = shift_repo
        self._attendance_repo = attendance_repo
        self._assistant_repo = assistant_repo
        self._coordinator_repo = coordinator_repo
        self._clock_port = clock_port
        self._uow = uow or NoOpUnitOfWork()

    def check_in(self, command: CheckInReservationCommand) -> ManageReservationResult:
        """Check in an active reservation (active on-duty assistant or lab/support coordinator)."""
        reservation = self._require_reservation(command.reservation_id)
        now = self._clock_port.now()
        if not self._is_lab_staff_authorized(command.actor_id, reservation.lab_id, now):
            raise AuthorizationError(
                f"Actor {command.actor_id or 'unknown'} is not authorized to check in "
                f"reservation {reservation.reservation_id} in lab {reservation.lab_id}."
            )
        with self._uow.transaction():
            reservation.check_in(now)
            self._reservation_repo.save(reservation)
        return ManageReservationResult(reservation=reservation)

    def cancel(self, command: CancelReservationCommand) -> ManageReservationResult:
        """Cancel an active reservation (owner student, active on-duty assistant, or coordinator)."""
        reservation = self._require_reservation(command.reservation_id)
        now = self._clock_port.now()
        if command.actor_id != reservation.student_id and not self._is_lab_staff_authorized(
            command.actor_id, reservation.lab_id, now
        ):
            raise AuthorizationError(
                f"Actor {command.actor_id or 'unknown'} is not authorized to cancel "
                f"reservation {reservation.reservation_id}."
            )
        with self._uow.transaction():
            reservation.cancel_by_student()
            self._reservation_repo.save(reservation)
        return ManageReservationResult(reservation=reservation)

    def complete(self, command: CompleteReservationCommand) -> ManageReservationResult:
        """Complete a checked-in reservation (owner student, active on-duty assistant, or coordinator)."""
        reservation = self._require_reservation(command.reservation_id)
        now = self._clock_port.now()
        if command.actor_id != reservation.student_id and not self._is_lab_staff_authorized(
            command.actor_id, reservation.lab_id, now
        ):
            raise AuthorizationError(
                f"Actor {command.actor_id or 'unknown'} is not authorized to complete "
                f"reservation {reservation.reservation_id}."
            )
        with self._uow.transaction():
            reservation.complete()
            self._reservation_repo.save(reservation)
        return ManageReservationResult(reservation=reservation)

    def _require_reservation(self, reservation_id: str) -> Reservation:
        reservation = self._reservation_repo.get_by_id(reservation_id)
        if reservation is None:
            raise NotFoundError(f"Reservation {reservation_id} was not found.")
        return reservation

    def _is_lab_staff_authorized(self, actor_id: str, lab_id: str, now: datetime) -> bool:
        if not actor_id:
            return False
        assistant = self._assistant_repo.get_by_id(actor_id)
        if assistant is not None:
            if assistant.status != AssistantStatus.ACTIVE:
                return False
            return self._is_assistant_on_duty(actor_id, lab_id, now)
        coordinator = self._coordinator_repo.get_by_id(actor_id)
        if coordinator is None:
            return False
        try:
            coordinator.assert_can_manage_lab(lab_id)
        except AuthorizationError:
            return False
        return True

    def _is_assistant_on_duty(self, assistant_id: str, lab_id: str, now: datetime) -> bool:
        if any(
            not record.is_closed() and record.lab_id == lab_id
            for record in self._attendance_repo.list_by_assistant(assistant_id)
        ):
            return True
        early = timedelta(minutes=self.EARLY_DUTY_MINUTES)
        for day in sorted({now.date(), (now + early).date()}):
            for shift in self._shift_repo.list_by_lab_and_date(lab_id, day):
                if (
                    shift.assistant_id == assistant_id
                    and shift.status == ShiftStatus.SCHEDULED
                    and shift.slot.start_datetime() - early <= now < shift.slot.end_datetime()
                ):
                    return True
        return False


class ReleaseNoShowReservationsUseCase:
    """Release active reservations whose 15-minute check-in window has elapsed."""

    def __init__(
        self,
        reservation_repo: ReservationRepository,
        clock_port: ClockPort,
        notification_port: NotificationPort | None = None,
        shift_repo: ShiftRepository | None = None,
        attendance_repo: AttendanceRepository | None = None,
        lab_repo: LaboratoryRepository | None = None,
        coordinator_repo: CoordinatorRepository | None = None,
    ) -> None:
        self._reservation_repo = reservation_repo
        self._clock_port = clock_port
        self._notification_port = notification_port
        self._shift_repo = shift_repo
        self._attendance_repo = attendance_repo
        self._lab_repo = lab_repo
        self._coordinator_repo = coordinator_repo

    def execute(self) -> ReleaseNoShowResult:
        """Scan eligible active reservations and mark overdue ones as RELEASED_NO_SHOW.

        When shift_repo and attendance_repo are provided, if the scheduled shift(s)
        covering a reservation have no check-in record, the student is not blamed for
        a no-show: the reservation is cancelled by the system and coordinators are
        alerted that the shift has no check-in past 15 minutes.
        """
        now = self._clock_port.now()
        cutoff = now - timedelta(minutes=Reservation.NO_SHOW_GRACE_MINUTES)
        candidates = self._reservation_repo.list_active_before(cutoff)

        released_ids: list[str] = []
        notified_shifts: set[str] = set()
        for reservation in candidates:
            if not reservation.is_no_show(now):
                continue

            uncovered_shifts = self._uncovered_scheduled_shifts(reservation)
            if uncovered_shifts:
                reservation.cancel_by_system()
                self._reservation_repo.save(reservation)
                lab_name = self._lab_name(reservation.lab_id)
                if self._notification_port is not None:
                    self._notification_port.notify(
                        recipient_id=reservation.student_id,
                        subject="Reserva cancelada: turno sin asistente",
                        body=(
                            f"Se canceló su reserva {reservation.reservation_id} en {lab_name} del "
                            f"{_describe_slot(reservation.slot)}, porque ningún asistente marcó "
                            "entrada para cubrir el turno y el laboratorio no se abrió a tiempo. "
                            "Esta cancelación no se registra como ausencia suya."
                        ),
                    )
                    self._notify_coordinators_missing_checkin(
                        uncovered_shifts, lab_name, notified_shifts
                    )
                continue

            reservation.release_no_show(now)
            self._reservation_repo.save(reservation)
            released_ids.append(reservation.reservation_id)
            if self._notification_port is not None:
                self._notification_port.notify(
                    recipient_id=reservation.student_id,
                    subject="Reserva liberada por no presentarse",
                    body=(
                        f"Se liberó su reserva {reservation.reservation_id} del "
                        f"{_describe_slot(reservation.slot)}, porque no se registró la llegada "
                        f"en los primeros {Reservation.NO_SHOW_GRACE_MINUTES} minutos."
                    ),
                )

        return ReleaseNoShowResult(
            released_reservation_ids=tuple(released_ids),
            released_count=len(released_ids),
        )

    def _uncovered_scheduled_shifts(self, reservation: Reservation) -> list[Shift]:
        """Return covering SCHEDULED shifts when none of them has an attendance check-in."""
        if self._shift_repo is None or self._attendance_repo is None:
            return []
        lab_shifts = self._shift_repo.list_by_lab_and_date(
            reservation.lab_id, reservation.slot.day_date
        )
        covering = [
            s
            for s in lab_shifts
            if s.status == ShiftStatus.SCHEDULED and s.slot.overlaps_with(reservation.slot)
        ]
        if not covering:
            return []
        for shift in covering:
            if any(
                record.shift_id == shift.shift_id
                for record in self._attendance_repo.list_by_assistant(shift.assistant_id)
            ):
                return []
        return covering

    def _lab_name(self, lab_id: str) -> str:
        lab = self._lab_repo.get_by_id(lab_id) if self._lab_repo is not None else None
        return lab.name if lab is not None else lab_id

    def _notify_coordinators_missing_checkin(
        self,
        shifts: list[Shift],
        lab_name: str,
        notified_shifts: set[str],
    ) -> None:
        if self._notification_port is None or self._coordinator_repo is None:
            return
        for shift in shifts:
            if shift.shift_id in notified_shifts:
                continue
            notified_shifts.add(shift.shift_id)
            recipients = {
                c.coordinator_id
                for c in self._coordinator_repo.list_by_role(CoordinatorRole.LAB_COORDINATOR)
                if c.assigned_lab_id == shift.lab_id
            }
            recipients.update(
                c.coordinator_id
                for c in self._coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR)
            )
            for recipient_id in sorted(recipients):
                self._notification_port.notify(
                    recipient_id=recipient_id,
                    subject=f"Turno sin marcar entrada: {lab_name}",
                    body=(
                        f"El turno {shift.shift_id} ({shift.assistant_id}) en {lab_name} del "
                        f"{_describe_slot(shift.slot)} no registra entrada después de "
                        f"{Reservation.NO_SHOW_GRACE_MINUTES} minutos y afectó reservas activas."
                    ),
                )


class MarkUncoveredShiftsUseCase:
    """Statement 3.5 / 4.1: a shift that ended with no check-in becomes UNCOVERED.

    For every SCHEDULED shift whose end is at or before ClockPort.now() and that has
    no attendance record, the shift is marked UNCOVERED, the lab's coordinator(s)
    and the support coordinator(s) are notified, and each ACTIVE reservation of that
    lab overlapping the shift whose slot is no longer covered by any other
    SCHEDULED/COMPLETED shift is cancelled by the system and its student notified.
    COMPLETED shifts, shifts with attendance and shifts of an already closed month
    (RN 5.3: a closed month is not corrected) are left untouched.
    """

    COVERING_STATUSES = (ShiftStatus.SCHEDULED, ShiftStatus.COMPLETED)

    def __init__(
        self,
        shift_repo: ShiftRepository,
        attendance_repo: AttendanceRepository,
        coordinator_repo: CoordinatorRepository,
        reservation_repo: ReservationRepository,
        clock_port: ClockPort,
        notification_port: NotificationPort | None = None,
        lab_repo: LaboratoryRepository | None = None,
        assistant_repo: AssistantRepository | None = None,
        closure_repo: MonthlyClosureRepository | None = None,
        uow: UnitOfWork | None = None,
    ) -> None:
        self._shift_repo = shift_repo
        self._attendance_repo = attendance_repo
        self._coordinator_repo = coordinator_repo
        self._reservation_repo = reservation_repo
        self._clock_port = clock_port
        self._notification_port = notification_port
        self._lab_repo = lab_repo
        self._assistant_repo = assistant_repo
        self._closure_repo = closure_repo
        self._uow = uow or NoOpUnitOfWork()

    def execute(self) -> MarkUncoveredShiftsResult:
        """Mark every ended shift without check-in as UNCOVERED and tell who must know."""
        now = self._clock_port.now()
        uncovered_ids: list[str] = []
        cancelled_ids: list[str] = []
        closed_months: dict[tuple[int, int], bool] = {}

        with self._uow.transaction():
            for shift in self._shift_repo.list_scheduled_ended_by(now):
                if shift.status != ShiftStatus.SCHEDULED or shift.slot.end_datetime() > now:
                    continue
                month = (shift.slot.day_date.year, shift.slot.day_date.month)
                if month not in closed_months:
                    closed_months[month] = (
                        self._closure_repo is not None
                        and self._closure_repo.get_by_month(*month) is not None
                    )
                if closed_months[month] or self._has_attendance(shift):
                    continue

                shift.mark_uncovered()
                self._shift_repo.save(shift)
                uncovered_ids.append(shift.shift_id)
                lab_name = self._lab_name(shift.lab_id)
                self._notify_coordinators(shift, lab_name)
                cancelled_ids.extend(self._cancel_uncovered_reservations(shift, lab_name))

        return MarkUncoveredShiftsResult(
            uncovered_shift_ids=tuple(uncovered_ids),
            cancelled_reservation_ids=tuple(cancelled_ids),
        )

    def _has_attendance(self, shift: Shift) -> bool:
        return any(
            record.shift_id == shift.shift_id
            for record in self._attendance_repo.list_by_assistant(shift.assistant_id)
        )

    def _lab_name(self, lab_id: str) -> str:
        lab = self._lab_repo.get_by_id(lab_id) if self._lab_repo is not None else None
        return lab.name if lab is not None else lab_id

    def _notify_coordinators(self, shift: Shift, lab_name: str) -> None:
        if self._notification_port is None:
            return
        recipients = {
            c.coordinator_id
            for c in self._coordinator_repo.list_by_role(CoordinatorRole.LAB_COORDINATOR)
            if c.assigned_lab_id == shift.lab_id
        }
        recipients.update(
            c.coordinator_id
            for c in self._coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR)
        )
        assistant = (
            self._assistant_repo.get_by_id(shift.assistant_id)
            if self._assistant_repo is not None
            else None
        )
        who = (
            f"{assistant.full_name} ({shift.assistant_id})"
            if assistant is not None
            else shift.assistant_id
        )
        for recipient_id in sorted(recipients):
            self._notification_port.notify(
                recipient_id=recipient_id,
                subject=f"Turno no cubierto: {lab_name}",
                body=(
                    f"Nadie marcó entrada en el turno {shift.shift_id} de {who} en {lab_name} "
                    f"del {_describe_slot(shift.slot)}, así que quedó como no cubierto."
                ),
            )

    def _cancel_uncovered_reservations(self, shift: Shift, lab_name: str) -> list[str]:
        affected = sorted(
            (
                r
                for r in self._reservation_repo.list_all()
                if r.status == ReservationStatus.ACTIVE
                and r.lab_id == shift.lab_id
                and r.slot.day_date == shift.slot.day_date
                and r.slot.overlaps_with(shift.slot)
            ),
            key=lambda r: (r.slot.start_time, r.reservation_id),
        )
        if not affected:
            return []
        lab_shifts = self._shift_repo.list_by_lab_and_date(shift.lab_id, shift.slot.day_date)
        cancelled: list[str] = []
        for reservation in affected:
            if is_slot_covered(shift.lab_id, reservation.slot, lab_shifts, self.COVERING_STATUSES):
                continue
            reservation.cancel_by_system()
            self._reservation_repo.save(reservation)
            cancelled.append(reservation.reservation_id)
            if self._notification_port is not None:
                self._notification_port.notify(
                    recipient_id=reservation.student_id,
                    subject="Reserva cancelada: turno sin asistente",
                    body=(
                        f"Se canceló su reserva {reservation.reservation_id} en {lab_name} del "
                        f"{_describe_slot(reservation.slot)}, porque el turno del asistente no "
                        "se cubrió y el laboratorio quedó sin atención. Puede reservar en otro "
                        "horario."
                    ),
                )
        return cancelled


class ChangeMachineStatusUseCase:
    """Statement 4.2: a workstation goes out of service and comes back once repaired.

    * Out of service: only the assistant on duty in the machine's lab may do it, that
      is an assistant with an open attendance record in that lab, or with a SCHEDULED
      shift there that covers ClockPort.now() (from EARLY_DUTY_MINUTES before its start,
      the same window in which the assistant may clock in). Every pending reservation
      of the machine (ACTIVE and not yet over) is cancelled by the system and its
      student notified; reservations in use (CHECKED_IN) or already over are kept.
    * Repaired: the assistant on duty in that lab or a coordinator who manages the
      lab (its lab coordinator or a support coordinator).

    Any other actor gets AuthorizationError.
    """

    EARLY_DUTY_MINUTES = 15

    def __init__(
        self,
        machine_repo: MachineRepository,
        reservation_repo: ReservationRepository,
        shift_repo: ShiftRepository,
        attendance_repo: AttendanceRepository,
        assistant_repo: AssistantRepository,
        coordinator_repo: CoordinatorRepository,
        clock_port: ClockPort,
        notification_port: NotificationPort | None = None,
        lab_repo: LaboratoryRepository | None = None,
        uow: UnitOfWork | None = None,
    ) -> None:
        self._machine_repo = machine_repo
        self._reservation_repo = reservation_repo
        self._shift_repo = shift_repo
        self._attendance_repo = attendance_repo
        self._assistant_repo = assistant_repo
        self._coordinator_repo = coordinator_repo
        self._clock_port = clock_port
        self._notification_port = notification_port
        self._lab_repo = lab_repo
        self._uow = uow or NoOpUnitOfWork()

    def execute(self, command: ChangeMachineStatusCommand) -> ChangeMachineStatusResult:
        """Toggle: an IN_SERVICE machine goes out of service, any other one is repaired."""
        machine = self._get_machine(command.machine_id)
        if machine.status == MachineStatus.IN_SERVICE:
            return self._mark_out_of_service(machine, command.actor_id)
        return self._mark_repaired(machine, command.actor_id)

    def mark_out_of_service(self, command: ChangeMachineStatusCommand) -> ChangeMachineStatusResult:
        """Take an IN_SERVICE machine out of service (assistant on duty only)."""
        machine = self._get_machine(command.machine_id)
        if machine.status != MachineStatus.IN_SERVICE:
            raise StateConflictError(f"Machine {machine.machine_id} is already {machine.status.value}.")
        return self._mark_out_of_service(machine, command.actor_id)

    def mark_repaired(self, command: ChangeMachineStatusCommand) -> ChangeMachineStatusResult:
        """Return an out-of-service machine to service (assistant on duty or coordinator)."""
        machine = self._get_machine(command.machine_id)
        if machine.status == MachineStatus.IN_SERVICE:
            raise StateConflictError(f"Machine {machine.machine_id} is already IN_SERVICE.")
        return self._mark_repaired(machine, command.actor_id)

    def _get_machine(self, machine_id: str) -> Machine:
        machine = self._machine_repo.get_by_id(machine_id)
        if machine is None:
            raise NotFoundError(f"Machine {machine_id} was not found.")
        return machine

    def _mark_out_of_service(self, machine: Machine, actor_id: str) -> ChangeMachineStatusResult:
        now = self._clock_port.now()
        assistant = self._assistant_repo.get_by_id(actor_id)
        if assistant is None:
            raise AuthorizationError(
                f"{actor_id or 'An unknown actor'} is not an assistant: only the assistant on duty "
                f"in lab {machine.lab_id} can mark machine {machine.machine_id} out of service."
            )
        assistant.assert_active()
        if not self._is_on_duty(actor_id, machine.lab_id, now):
            raise AuthorizationError(
                f"Assistant {actor_id} is not on duty in lab {machine.lab_id}: only the assistant "
                f"on duty can mark machine {machine.machine_id} out of service."
            )

        lab_name = self._lab_name(machine.lab_id)
        cancelled: list[str] = []
        cancelled_reservations: list[Reservation] = []
        with self._uow.transaction():
            machine.mark_out_of_service()
            self._machine_repo.save(machine)

            for reservation in self._reservation_repo.list_all():
                # RN 4.2: the machine's pending reservations (not yet used and not yet over)
                # are cancelled and each affected student is told.
                if (
                    reservation.machine_id != machine.machine_id
                    or reservation.status != ReservationStatus.ACTIVE
                    or reservation.slot.end_datetime() <= now
                ):
                    continue
                reservation.cancel_by_system()
                self._reservation_repo.save(reservation)
                cancelled.append(reservation.reservation_id)
                cancelled_reservations.append(reservation)

        if self._notification_port is not None:
            for reservation in cancelled_reservations:
                self._notification_port.notify(
                    recipient_id=reservation.student_id,
                    subject="Reserva cancelada: equipo fuera de servicio",
                    body=(
                        f"Se canceló su reserva {reservation.reservation_id} en el equipo "
                        f"{machine.code} de {lab_name} del {_describe_slot(reservation.slot)}, "
                        "porque el equipo quedó fuera de servicio. Puede reservar otro equipo "
                        "disponible."
                    ),
                )
        return ChangeMachineStatusResult(machine=machine, cancelled_reservation_ids=tuple(cancelled))

    def _mark_repaired(self, machine: Machine, actor_id: str) -> ChangeMachineStatusResult:
        now = self._clock_port.now()
        assistant = self._assistant_repo.get_by_id(actor_id)
        if assistant is not None:
            assistant.assert_active()
            if not self._is_on_duty(actor_id, machine.lab_id, now):
                raise AuthorizationError(
                    f"Assistant {actor_id} is not on duty in lab {machine.lab_id}: only the "
                    f"assistant on duty or a coordinator can mark machine {machine.machine_id} "
                    "as repaired."
                )
        else:
            coordinator = self._coordinator_repo.get_by_id(actor_id)
            if coordinator is None:
                raise AuthorizationError(
                    f"{actor_id or 'An unknown actor'} is neither an assistant nor a coordinator: "
                    f"cannot mark machine {machine.machine_id} as repaired."
                )
            coordinator.assert_can_manage_lab(machine.lab_id)

        with self._uow.transaction():
            machine.mark_repaired()
            self._machine_repo.save(machine)
        return ChangeMachineStatusResult(machine=machine, cancelled_reservation_ids=())

    def _is_on_duty(self, assistant_id: str, lab_id: str, now: datetime) -> bool:
        """Open attendance in the lab, or a SCHEDULED shift there covering ``now``."""
        if any(
            not record.is_closed() and record.lab_id == lab_id
            for record in self._attendance_repo.list_by_assistant(assistant_id)
        ):
            return True
        early = timedelta(minutes=self.EARLY_DUTY_MINUTES)
        for day in sorted({now.date(), (now + early).date()}):
            for shift in self._shift_repo.list_by_lab_and_date(lab_id, day):
                if (
                    shift.assistant_id == assistant_id
                    and shift.status == ShiftStatus.SCHEDULED
                    and shift.slot.start_datetime() - early <= now < shift.slot.end_datetime()
                ):
                    return True
        return False

    def _lab_name(self, lab_id: str) -> str:
        lab = self._lab_repo.get_by_id(lab_id) if self._lab_repo is not None else None
        return lab.name if lab is not None else lab_id


class RecordAttendanceUseCase:
    """Statement 3.5: an assistant clocks in and out of a shift at ClockPort.now().

    Check-in: the assistant and the shift must exist (NotFoundError), the assistant must
    be active (InactiveAssistantError), the shift must be the assistant's and still
    SCHEDULED (StateConflictError), the assistant must not have another open record
    (AttendanceAlreadyOpenError), the month must not be closed, the shift must not
    already have an attendance record, and check-in must occur within
    [shift.start - 15m, shift.end) (StateConflictError).
    Check-out: closes the assistant's latest open record (of ``shift_id`` when given;
    NotFoundError if none); it must be at least one minute after the check-in
    (AttendanceTooShortError).
    Admin close: allows an authorized coordinator to close a forgotten open record
    with an explicit check_out_time <= shift.end and a reason.
    """

    EARLY_CHECKIN_MINUTES = 15

    def __init__(
        self,
        assistant_repo: AssistantRepository,
        shift_repo: ShiftRepository,
        attendance_repo: AttendanceRepository,
        clock_port: ClockPort,
        closure_repo: MonthlyClosureRepository | None = None,
        coordinator_repo: CoordinatorRepository | None = None,
        notification_port: NotificationPort | None = None,
    ) -> None:
        self._assistant_repo = assistant_repo
        self._shift_repo = shift_repo
        self._attendance_repo = attendance_repo
        self._clock_port = clock_port
        self._closure_repo = closure_repo
        self._coordinator_repo = coordinator_repo
        self._notification_port = notification_port

    def check_in(self, command: CheckInCommand) -> RecordAttendanceResult:
        """Open an attendance record for one of the assistant's SCHEDULED shifts."""
        assistant = self._require_assistant(command.assistant_id)
        assistant.assert_active()
        shift = self._shift_repo.get_by_id(command.shift_id)
        if shift is None:
            raise NotFoundError(f"Shift {command.shift_id} was not found.")
        if shift.assistant_id != command.assistant_id:
            raise StateConflictError(
                f"Shift {shift.shift_id} is assigned to {shift.assistant_id}, not {command.assistant_id}."
            )
        if shift.status != ShiftStatus.SCHEDULED:
            raise StateConflictError(
                f"Shift {shift.shift_id} is {shift.status.value}; only a SCHEDULED shift accepts a check-in."
            )
        # A shift has a single assistant, so this also rules out a second open record
        # for the same shift.
        open_record = self._latest_open_record(command.assistant_id)
        if open_record is not None:
            raise AttendanceAlreadyOpenError(
                f"Assistant {command.assistant_id} already has an open attendance record "
                f"({open_record.record_id})."
            )
        if (
            self._closure_repo is not None
            and self._closure_repo.get_by_month(shift.slot.day_date.year, shift.slot.day_date.month)
            is not None
        ):
            raise StateConflictError(
                f"Cannot check in to shift {shift.shift_id}: month "
                f"{shift.slot.day_date.year:04d}-{shift.slot.day_date.month:02d} is closed."
            )
        if any(
            existing.shift_id == shift.shift_id
            for existing in self._attendance_repo.list_by_assistant(command.assistant_id)
        ):
            raise StateConflictError(
                f"Shift {shift.shift_id} already has a recorded attendance."
            )

        now = self._clock_port.now()
        earliest = shift.slot.start_datetime() - timedelta(minutes=self.EARLY_CHECKIN_MINUTES)
        if now < earliest:
            raise StateConflictError(
                f"Too early to check in for shift {shift.shift_id}: check-in opens at "
                f"{earliest.strftime('%Y-%m-%d %H:%M')}."
            )
        if now >= shift.slot.end_datetime():
            raise StateConflictError(
                f"Too late to check in for shift {shift.shift_id}: shift ended at "
                f"{shift.slot.end_datetime().strftime('%Y-%m-%d %H:%M')}."
            )

        record = AttendanceRecord(
            record_id=command.record_id,
            shift_id=shift.shift_id,
            assistant_id=command.assistant_id,
            lab_id=shift.lab_id,
            check_in=now,
            check_out=None,
        )
        _insert_or_save(self._attendance_repo, record)
        return RecordAttendanceResult(record=record)

    def check_out(self, command: CheckOutCommand) -> RecordAttendanceResult:
        """Close the assistant's open attendance record at the current time."""
        self._require_assistant(command.assistant_id)
        record = self._latest_open_record(command.assistant_id, command.shift_id)
        if record is None:
            raise NotFoundError(
                f"No open attendance record found for assistant {command.assistant_id}."
            )
        now = self._clock_port.now()
        if now.replace(second=0, microsecond=0) <= record.check_in.replace(second=0, microsecond=0):
            raise AttendanceTooShortError(
                "Check-out must be at least one minute after check-in "
                f"({record.check_in.strftime('%Y-%m-%d %H:%M')})."
            )
        record.close_attendance(now)
        self._attendance_repo.save(record)
        return RecordAttendanceResult(record=record)

    def admin_close_open_record(
        self, command: AdminCloseAttendanceCommand
    ) -> RecordAttendanceResult:
        """Administratively close a forgotten open attendance record by an authorized coordinator."""
        if not isinstance(command.reason, str) or not command.reason.strip():
            raise InvariantViolationError("reason must be a non-empty string.")
        if not isinstance(command.check_out_time, datetime):
            raise InvariantViolationError("check_out_time must be a valid datetime.")
        if self._coordinator_repo is None:
            raise AuthorizationError("Coordinator repository is not configured for admin checkout.")

        coordinator = self._coordinator_repo.get_by_id(command.coordinator_id)
        if coordinator is None:
            raise AuthorizationError(
                f"Coordinator {command.coordinator_id} was not found or is not authorized."
            )
        record = self._attendance_repo.get_by_id(command.record_id)
        if record is None:
            raise NotFoundError(f"Attendance record {command.record_id} was not found.")
        if record.is_closed():
            raise StateConflictError(f"Attendance record {record.record_id} is already closed.")

        shift = self._shift_repo.get_by_id(record.shift_id)
        if shift is None:
            raise NotFoundError(f"Shift {record.shift_id} was not found.")
        coordinator.assert_can_manage_lab(shift.lab_id)

        if (
            self._closure_repo is not None
            and self._closure_repo.get_by_month(record.check_in.year, record.check_in.month)
            is not None
        ):
            raise StateConflictError(
                f"Cannot close attendance record {record.record_id}: month "
                f"{record.check_in.year:04d}-{record.check_in.month:02d} is already closed."
            )

        if command.check_out_time <= record.check_in:
            raise InvariantViolationError("check_out_time must be strictly after check_in.")
        if command.check_out_time > shift.slot.end_datetime():
            raise InvariantViolationError(
                f"check_out_time ({command.check_out_time.strftime('%Y-%m-%d %H:%M')}) cannot "
                f"exceed shift end ({shift.slot.end_datetime().strftime('%Y-%m-%d %H:%M')})."
            )
        if command.check_out_time.replace(second=0, microsecond=0) <= record.check_in.replace(
            second=0, microsecond=0
        ):
            raise AttendanceTooShortError(
                "Administrative check-out must be at least one minute after check-in "
                f"({record.check_in.strftime('%Y-%m-%d %H:%M')})."
            )

        record.close_attendance(command.check_out_time)
        self._attendance_repo.save(record)

        if self._notification_port is not None:
            cleaned_reason = command.reason.strip()
            body = (
                f"El registro de asistencia {record.record_id} del turno {record.shift_id} "
                f"fue cerrado administrativamente por {coordinator.full_name} "
                f"({coordinator.coordinator_id}) con hora de salida "
                f"{command.check_out_time.strftime('%Y-%m-%d %H:%M')}. Motivo: {cleaned_reason}."
            )
            for recipient_id in (record.assistant_id, coordinator.coordinator_id):
                self._notification_port.notify(
                    recipient_id=recipient_id,
                    subject="Cierre administrativo de asistencia",
                    body=body,
                )

        return RecordAttendanceResult(record=record)

    def _require_assistant(self, assistant_id: str) -> Assistant:
        assistant = self._assistant_repo.get_by_id(assistant_id)
        if assistant is None:
            raise NotFoundError(f"Assistant {assistant_id} was not found.")
        return assistant

    def _latest_open_record(
        self, assistant_id: str, shift_id: str | None = None
    ) -> AttendanceRecord | None:
        open_records = [
            r
            for r in self._attendance_repo.list_by_assistant(assistant_id)
            if not r.is_closed() and (not shift_id or r.shift_id == shift_id)
        ]
        return open_records[-1] if open_records else None


class CloseMonthUseCase:
    """CU-12: Consolidate attendance, export payroll, and freeze monthly closure."""

    def __init__(
        self,
        coordinator_repo: CoordinatorRepository,
        assistant_repo: AssistantRepository,
        attendance_repo: AttendanceRepository,
        tariff_policy_repo: TariffPolicyRepository,
        closure_repo: MonthlyClosureRepository,
        exporter_port: BecasFileExportPort,
        notification_port: NotificationPort,
        clock_port: ClockPort,
        domain_service: PayrollConsolidationDomainService | None = None,
        shift_repo: ShiftRepository | None = None,
        uow: UnitOfWork | None = None,
    ) -> None:
        # shift_repo is needed to apply the surcharge by scheduled shift start;
        # it is optional only so older wiring keeps working (check-in fallback).
        self._coordinator_repo = coordinator_repo
        self._assistant_repo = assistant_repo
        self._attendance_repo = attendance_repo
        self._tariff_policy_repo = tariff_policy_repo
        self._closure_repo = closure_repo
        self._exporter_port = exporter_port
        self._notification_port = notification_port
        self._clock_port = clock_port
        self._shift_repo = shift_repo
        self._domain_service = domain_service or PayrollConsolidationDomainService()
        self._uow = uow or NoOpUnitOfWork()

    def execute(self, command: CloseMonthCommand) -> CloseMonthResult:
        """Validate closure preconditions, consolidate hours, export Becas file, and save."""
        if isinstance(command.month, bool) or not (1 <= command.month <= 12):
            raise MonthClosureError("month must be between 1 and 12.")
        if isinstance(command.year, bool) or command.year < 2000:
            raise MonthClosureError("year must be >= 2000.")

        coordinator = self._coordinator_repo.get_by_id(command.coordinator_id)
        if coordinator is None:
            raise InvariantViolationError(f"Coordinator {command.coordinator_id} was not found.")
        if coordinator.role != CoordinatorRole.SUPPORT_COORDINATOR:
            raise AuthorizationError(
                f"Coordinator {coordinator.coordinator_id} lacks SUPPORT_COORDINATOR role for month closure."
            )

        now = self._clock_port.now()
        first_day_next_month = (
            date(command.year + 1, 1, 1)
            if command.month == 12
            else date(command.year, command.month + 1, 1)
        )
        if now.date() < first_day_next_month:
            raise MonthClosureError(
                f"Month {command.year:04d}-{command.month:02d} cannot be closed before "
                f"{first_day_next_month.isoformat()}."
            )

        if self._closure_repo.get_by_month(command.year, command.month) is not None:
            raise MonthClosureError(
                f"Month {command.year:04d}-{command.month:02d} has already been closed."
            )

        tariff_policy = self._tariff_policy_repo.get_effective_for(
            date(command.year, command.month, 1)
        )
        if tariff_policy is None:
            raise MonthClosureError(
                f"No effective tariff policy found for {command.year:04d}-{command.month:02d}."
            )

        attendance_records = self._attendance_repo.list_by_month(command.year, command.month)
        assistants = self._assistant_repo.list_all()
        shifts_by_id = self._load_shifts(attendance_records)

        # Hours already worked in the previous month count toward ISO weeks that
        # straddle the month boundary.
        prev_year, prev_month = (
            (command.year - 1, 12) if command.month == 1 else (command.year, command.month - 1)
        )
        month_weeks = {(r.assistant_id, r.iso_week()) for r in attendance_records}
        prior_week_records = [
            r
            for r in self._attendance_repo.list_by_month(prev_year, prev_month)
            if (r.assistant_id, r.iso_week()) in month_weeks
        ]

        lines, total_payout, total_excess_hours = self._domain_service.consolidate_month(
            year=command.year,
            month=command.month,
            assistants=assistants,
            attendance_records=attendance_records,
            tariff_policy=tariff_policy,
            shifts_by_id=shifts_by_id,
            prior_week_records=prior_week_records,
        )

        export_artifact = self._exporter_port.export_monthly_payroll(
            year=command.year,
            month=command.month,
            lines=lines,
            total_payout=total_payout,
        )

        closure = MonthlyClosure(
            year=command.year,
            month=command.month,
            closed_at=now,
            closed_by=coordinator.coordinator_id,
            tariff_policy=tariff_policy,
            lines=lines,
            total_payout=total_payout,
            total_excess_hours=total_excess_hours,
            export_reference=export_artifact.reference,
        )
        with self._uow.transaction():
            self._closure_repo.save(closure)

        support_recipients = {
            c.coordinator_id
            for c in self._coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR)
        }
        support_recipients.add(coordinator.coordinator_id)
        sorted_recipients = sorted(support_recipients)

        excess_lines = [line for line in lines if line.unpaid_excess_hours > Decimal("0")]
        if excess_lines:
            excess_details = "; ".join(
                f"{line.assistant_name} ({line.assistant_id}): {_format_hours(line.unpaid_excess_hours)} h"
                for line in excess_lines
            )
            for recipient_id in sorted_recipients:
                self._notification_port.notify(
                    recipient_id=recipient_id,
                    subject=f"Horas sobre el tope sin pagar ({command.year:04d}-{command.month:02d})",
                    body=(
                        f"Hay {_format_hours(total_excess_hours)} h trabajadas por encima del tope semanal "
                        f"que no se pagarán. Detalle: {excess_details}."
                    ),
                )

        for recipient_id in sorted_recipients:
            self._notification_port.notify(
                recipient_id=recipient_id,
                subject=f"Mes cerrado ({command.year:04d}-{command.month:02d})",
                body=(
                    f"Se cerró el mes {command.year:04d}-{command.month:02d} con {len(lines)} "
                    f"asistente(s). Total a pagar: {total_payout.amount} {total_payout.currency}; "
                    f"horas sobre el tope sin pagar: {_format_hours(total_excess_hours)} h. "
                    f"Archivo para Becas: {export_artifact.reference}."
                ),
            )

        return CloseMonthResult(closure=closure, export_artifact=export_artifact)

    def _load_shifts(self, records: list[AttendanceRecord]) -> dict[str, Shift] | None:
        """Load the scheduled shift of every attendance record being paid."""
        if self._shift_repo is None:
            return None
        shifts: dict[str, Shift] = {}
        for record in records:
            if record.shift_id in shifts:
                continue
            shift = self._shift_repo.get_by_id(record.shift_id)
            if shift is None:
                raise MonthClosureError(
                    f"Shift {record.shift_id} for attendance record {record.record_id} was not found."
                )
            shifts[record.shift_id] = shift
        return shifts
