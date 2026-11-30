"""Serialization, state snapshot building, and runtime container for CompuLab web API."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from http import HTTPStatus
from pathlib import Path
import threading
from typing import Any
import uuid

from compulab.domain.entities import (
    AttendanceRecord,
    Machine,
    MonthlyClosure,
    MonthlyPayrollLine,
    Reservation,
    Shift,
)
from compulab.domain.exceptions import (
    AttendanceAlreadyOpenError,
    AttendanceTooShortError,
    AuthorizationError,
    AvailabilityRejectedError,
    DomainError,
    InactiveAssistantError,
    InvariantViolationError,
    LabClosedError,
    MachineUnavailableError,
    MonthClosureError,
    NotFoundError,
    OverlapError,
    ReservationLimitError,
    StateConflictError,
    WeeklyCapExceededError,
)
from compulab.domain.value_objects import CoordinatorRole, MachineStatus, ShiftStatus
from compulab.infrastructure.persistence import PersistenceStore, open_store
from compulab.web.seed import (
    DEFAULT_DB_PATH,
    AppContainer,
    create_persistent_container,
    refresh_shared_state,
)

DEFAULT_FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"

WEEKDAY_LABELS = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")

ERROR_MAPPING: dict[type[DomainError], tuple[int, str]] = {
    AuthorizationError: (int(HTTPStatus.FORBIDDEN), "AUTHORIZATION_ERROR"),
    InvariantViolationError: (int(HTTPStatus.BAD_REQUEST), "INVARIANT_VIOLATION"),
    StateConflictError: (int(HTTPStatus.CONFLICT), "INVARIANT_VIOLATION"),
    NotFoundError: (int(HTTPStatus.NOT_FOUND), "NOT_FOUND"),
    OverlapError: (int(HTTPStatus.CONFLICT), "OVERLAP_ERROR"),
    WeeklyCapExceededError: (int(HTTPStatus.CONFLICT), "WEEKLY_CAP_EXCEEDED"),
    AvailabilityRejectedError: (int(HTTPStatus.CONFLICT), "AVAILABILITY_REJECTED"),
    InactiveAssistantError: (int(HTTPStatus.CONFLICT), "INACTIVE_ASSISTANT"),
    LabClosedError: (int(HTTPStatus.CONFLICT), "LAB_CLOSED"),
    MachineUnavailableError: (int(HTTPStatus.CONFLICT), "MACHINE_UNAVAILABLE"),
    ReservationLimitError: (int(HTTPStatus.CONFLICT), "RESERVATION_LIMIT"),
    MonthClosureError: (int(HTTPStatus.CONFLICT), "MONTH_CLOSURE_ERROR"),
    AttendanceAlreadyOpenError: (int(HTTPStatus.CONFLICT), "ATTENDANCE_ALREADY_OPEN"),
    AttendanceTooShortError: (int(HTTPStatus.CONFLICT), "ATTENDANCE_TOO_SHORT"),
}


def decimal_to_float(value: Decimal) -> float:
    """Convert a Decimal to a JSON-serializable float."""
    return float(value)


def serialize_shift(shift: Shift) -> dict[str, Any]:
    """Serialize a Shift entity into a ShiftDTO dict."""
    return {
        "shift_id": shift.shift_id,
        "lab_id": shift.lab_id,
        "assistant_id": shift.assistant_id,
        "day_date": shift.slot.day_date.isoformat(),
        "weekday": shift.slot.day_date.weekday(),
        "weekday_label": WEEKDAY_LABELS[shift.slot.day_date.weekday()],
        "start_time": shift.slot.start_time.strftime("%H:%M"),
        "end_time": shift.slot.end_time.strftime("%H:%M"),
        "duration_hours": decimal_to_float(shift.duration_hours()),
        "status": shift.status.value,
        "qualifies_for_surcharge": shift.qualifies_for_surcharge(),
        "accepted_outside_availability": shift.accepted_outside_availability,
        "iso_week": list(shift.slot.iso_week()),
    }


def serialize_machine(machine: Machine) -> dict[str, Any]:
    """Serialize a Machine entity into a MachineDTO dict."""
    return {
        "machine_id": machine.machine_id,
        "lab_id": machine.lab_id,
        "code": machine.code,
        "status": machine.status.value,
    }


def serialize_reservation(res: Reservation, now: datetime) -> dict[str, Any]:
    """Serialize a Reservation entity into a ReservationDTO dict."""
    return {
        "reservation_id": res.reservation_id,
        "lab_id": res.lab_id,
        "machine_id": res.machine_id,
        "student_id": res.student_id,
        "day_date": res.slot.day_date.isoformat(),
        "start_time": res.slot.start_time.strftime("%H:%M"),
        "end_time": res.slot.end_time.strftime("%H:%M"),
        "duration_hours": decimal_to_float(res.duration_hours()),
        "status": res.status.value,
        "created_at": res.created_at.isoformat(timespec="minutes"),
        "is_occupying": res.is_occupying(),
        "is_no_show_now": res.is_no_show(now),
    }


def serialize_attendance(record: AttendanceRecord, shift: Shift | None = None) -> dict[str, Any]:
    """Serialize an AttendanceRecord entity into an AttendanceDTO dict.

    ``shift`` is the record's scheduled shift: the surcharge follows its start
    (18:00 or later, or weekend). Without it the check-in time is used.
    """
    return {
        "record_id": record.record_id,
        "shift_id": record.shift_id,
        "assistant_id": record.assistant_id,
        "lab_id": record.lab_id,
        "check_in": record.check_in.isoformat(timespec="minutes"),
        "check_out": record.check_out.isoformat(timespec="minutes") if record.check_out else None,
        "is_closed": record.is_closed(),
        "worked_hours": decimal_to_float(record.worked_hours()) if record.is_closed() else 0.0,
        "qualifies_for_surcharge": record.qualifies_for_surcharge(shift),
        "iso_week": list(record.iso_week()),
    }


def attendance_shift(container: AppContainer, record: AttendanceRecord) -> Shift | None:
    """Return the scheduled shift of an attendance record, if it is still known."""
    return container.shift_repo.get_by_id(record.shift_id)


def serialize_payroll_line(line: MonthlyPayrollLine) -> dict[str, Any]:
    """Serialize a MonthlyPayrollLine into a PayrollLineDTO dict."""
    return {
        "assistant_id": line.assistant_id,
        "student_id": line.student_id,
        "assistant_name": line.assistant_name,
        "category": line.category.value,
        "regular_hours": decimal_to_float(line.regular_hours),
        "surcharge_hours": decimal_to_float(line.surcharge_hours),
        "unpaid_excess_hours": decimal_to_float(line.unpaid_excess_hours),
        "base_rate": decimal_to_float(line.base_rate.amount),
        "surcharge_rate": decimal_to_float(line.surcharge_rate.amount),
        "total_pay": decimal_to_float(line.total_pay.amount),
        "currency": line.total_pay.currency,
    }


def serialize_closure(
    closure: MonthlyClosure,
    csv_content: str | None = None,
    filename: str | None = None,
) -> dict[str, Any]:
    """Serialize a MonthlyClosure into a ClosureDTO dict."""
    return {
        "year": closure.year,
        "month": closure.month,
        "period": f"{closure.year:04d}-{closure.month:02d}",
        "closed_at": closure.closed_at.isoformat(timespec="minutes"),
        "closed_by": closure.closed_by,
        "tariff_policy_id": closure.tariff_policy.policy_id,
        "total_payout": decimal_to_float(closure.total_payout.amount),
        "currency": closure.total_payout.currency,
        "total_excess_hours": decimal_to_float(closure.total_excess_hours),
        "export_reference": closure.export_reference,
        "filename": filename or f"becas_payroll_{closure.year:04d}_{closure.month:02d}.csv",
        "csv_content": csv_content,
        "lines": [serialize_payroll_line(line) for line in closure.lines],
    }


def collect_all_shifts(container: AppContainer, now_date: date) -> list[Shift]:
    """Collect and sort all known shifts around now_date."""
    seen: dict[str, Shift] = {}
    labs = container.lab_repo.list_all()
    dates_to_check = set(container.known_shift_dates)
    for offset in range(-7, 15):
        dates_to_check.add(now_date + timedelta(days=offset))
    for lab in labs:
        for day_d in dates_to_check:
            for shift in container.shift_repo.list_by_lab_and_date(lab.lab_id, day_d):
                seen[shift.shift_id] = shift
    return sorted(
        seen.values(),
        key=lambda s: (s.slot.day_date, s.slot.start_time, s.lab_id, s.shift_id),
    )


def collect_attendance(container: AppContainer, now_date: date) -> list[AttendanceRecord]:
    """Collect and sort all attendance records across known months."""
    seen: dict[str, AttendanceRecord] = {}
    months = set(container.known_attendance_months)
    months.add((now_date.year, now_date.month))
    for year, month in sorted(months):
        for rec in container.attendance_repo.list_by_month(year, month):
            seen[rec.record_id] = rec
    return sorted(seen.values(), key=lambda r: (r.check_in, r.record_id))


def build_state_payload(
    container: AppContainer,
    viewer_persona_id: str | None = None,
    viewer_role: str | None = None,
) -> dict[str, Any]:
    """Build the complete JSON-serializable state snapshot for GET /api/state."""
    now = container.clock.now()
    now_date = now.date()
    now_time = now.time()
    iso_year, iso_week = now_date.isocalendar()[:2]
    current_week = (iso_year, iso_week)
    redact_emails = viewer_persona_id is None or viewer_role == "student"

    labs = sorted(container.lab_repo.list_all(), key=lambda lab: lab.lab_id)
    coordinators = sorted(
        container.coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR)
        + container.coordinator_repo.list_by_role(CoordinatorRole.LAB_COORDINATOR),
        key=lambda c: c.coordinator_id,
    )
    assistants = sorted(container.assistant_repo.list_all(), key=lambda a: a.assistant_id)
    all_shifts = collect_all_shifts(container, now_date)
    all_reservations = sorted(
        container.reservation_repo.list_all(),
        key=lambda r: (r.slot.day_date, r.slot.start_time, r.reservation_id),
    )

    all_machines: list[Machine] = []
    machines_by_lab: dict[str, list[Machine]] = {}
    for lab in labs:
        lab_machines = sorted(
            container.machine_repo.list_by_lab(lab.lab_id),
            key=lambda m: m.code,
        )
        machines_by_lab[lab.lab_id] = lab_machines
        all_machines.extend(lab_machines)

    labs_payload: list[dict[str, Any]] = []
    open_labs_now = 0
    total_out_of_service = 0
    total_in_service = 0
    total_weekly_res_hours = Decimal("0")
    total_weekly_shift_hours = Decimal("0")

    for lab in labs:
        lab_machines = machines_by_lab[lab.lab_id]
        in_service = sum(1 for m in lab_machines if m.status == MachineStatus.IN_SERVICE)
        out_of_service = sum(1 for m in lab_machines if m.status == MachineStatus.OUT_OF_SERVICE)
        total_in_service += in_service
        total_out_of_service += out_of_service

        active_shift = next(
            (
                s
                for s in all_shifts
                if s.lab_id == lab.lab_id
                and s.status == ShiftStatus.SCHEDULED
                and s.slot.day_date == now_date
                and s.slot.start_time <= now_time < s.slot.end_time
            ),
            None,
        )
        if active_shift is not None:
            open_labs_now += 1

        occupied_now = sum(
            1
            for r in all_reservations
            if r.lab_id == lab.lab_id
            and r.is_occupying()
            and r.slot.day_date == now_date
            and r.slot.start_time <= now_time < r.slot.end_time
        )

        lab_week_shift_hours = sum(
            (
                s.duration_hours()
                for s in all_shifts
                if s.lab_id == lab.lab_id
                and s.status in (ShiftStatus.SCHEDULED, ShiftStatus.COMPLETED)
                and s.slot.iso_week() == current_week
            ),
            Decimal("0"),
        )
        lab_week_res_hours = sum(
            (
                r.duration_hours()
                for r in all_reservations
                if r.lab_id == lab.lab_id
                and r.counts_toward_weekly_limit()
                and r.slot.iso_week() == current_week
            ),
            Decimal("0"),
        )
        total_weekly_shift_hours += lab_week_shift_hours
        total_weekly_res_hours += lab_week_res_hours

        capacity_hours = lab_week_shift_hours * Decimal(max(in_service, 1))
        occupancy_pct = (
            float((lab_week_res_hours / capacity_hours) * Decimal("100"))
            if capacity_hours > Decimal("0")
            else 0.0
        )

        labs_payload.append(
            {
                "lab_id": lab.lab_id,
                "name": lab.name,
                "campus": lab.campus,
                "total_machines": lab.total_machines,
                "in_service_count": in_service,
                "out_of_service_count": out_of_service,
                "is_open_now": active_shift is not None,
                "active_shift": serialize_shift(active_shift) if active_shift else None,
                "occupied_machines_now": occupied_now,
                "weekly_shift_hours": decimal_to_float(lab_week_shift_hours),
                "weekly_reserved_hours": decimal_to_float(lab_week_res_hours),
                "weekly_occupancy_percent": round(occupancy_pct, 2),
            }
        )

    assistants_payload: list[dict[str, Any]] = []
    for assistant in assistants:
        week_shifts = container.shift_repo.list_by_assistant_and_week(
            assistant.assistant_id, iso_year, iso_week
        )
        assigned_week_hours = sum(
            (
                s.duration_hours()
                for s in week_shifts
                if s.status in (ShiftStatus.SCHEDULED, ShiftStatus.COMPLETED)
            ),
            Decimal("0"),
        )
        assistants_payload.append(
            {
                "assistant_id": assistant.assistant_id,
                "student_id": assistant.student_id,
                "full_name": assistant.full_name,
                "email": "" if redact_emails else assistant.email,
                "category": assistant.category.value,
                "weekly_hours_cap": decimal_to_float(assistant.weekly_hours_cap),
                "assigned_hours_current_week": decimal_to_float(assigned_week_hours),
                "status": assistant.status.value,
                "availability": [
                    {
                        "lab_id": block.lab_id,
                        "weekday": block.weekday,
                        "weekday_label": WEEKDAY_LABELS[block.weekday],
                        "start_time": block.start_time.strftime("%H:%M"),
                        "end_time": block.end_time.strftime("%H:%M"),
                    }
                    for block in assistant.availability
                ],
            }
        )

    students_payload: list[dict[str, Any]] = []
    for student in container.students:
        student_res = container.reservation_repo.list_by_student(student.student_id)
        weekly_hours = sum(
            (
                r.duration_hours()
                for r in student_res
                if r.counts_toward_weekly_limit() and r.slot.iso_week() == current_week
            ),
            Decimal("0"),
        )
        has_occupying = any(r.is_occupying() for r in student_res)
        students_payload.append(
            {
                "student_id": student.student_id,
                "full_name": student.full_name,
                "email": (
                    student.email
                    if (
                        not redact_emails
                        and viewer_role in ("coordinator", "support")
                    )
                    or student.student_id == viewer_persona_id
                    else ""
                ),
                "active": student.active,
                "weekly_hours_used": decimal_to_float(weekly_hours),
                "weekly_hours_limit": 6.0,
                "has_occupying_reservation": has_occupying,
            }
        )

    tariff = container.tariff_policy_repo.get_effective_for(now_date)
    tariff_payload = (
        {
            "policy_id": tariff.policy_id,
            "effective_from": tariff.effective_from.isoformat(),
            "rate_cat_a": decimal_to_float(tariff.rate_cat_a.amount),
            "rate_cat_b": decimal_to_float(tariff.rate_cat_b.amount),
            "surcharge_percent": decimal_to_float(tariff.surcharge_percent),
            "currency": tariff.rate_cat_a.currency,
        }
        if tariff is not None
        else None
    )

    closures_payload: list[dict[str, Any]] = []
    for year, month in sorted(set(container.closed_months)):
        closure = container.closure_repo.get_by_month(year, month)
        if closure is not None:
            artifact = container.exported_artifacts.get((year, month))
            closures_payload.append(
                serialize_closure(
                    closure,
                    csv_content=artifact.content if artifact else None,
                    filename=artifact.filename if artifact else None,
                )
            )

    attendance_records = collect_attendance(container, now_date)
    eligible_no_shows = sum(1 for r in all_reservations if r.is_no_show(now))
    active_reservations = sum(1 for r in all_reservations if r.is_occupying())

    if viewer_persona_id is None:
        visible_notifications: list[Any] = []
    else:
        list_for_recipient = getattr(container.notifications, "list_for_recipient", None)
        if callable(list_for_recipient):
            visible_notifications = list(list_for_recipient(viewer_persona_id))
        else:
            sent_list = getattr(container.notifications, "sent", [])
            visible_notifications = [n for n in sent_list if n.recipient_id == viewer_persona_id]

    return {
        "clock": now.isoformat(timespec="seconds"),
        "clock_display": now.strftime("%Y-%m-%d %H:%M"),
        "clock_date": now_date.isoformat(),
        "clock_time": now_time.strftime("%H:%M"),
        "clock_weekday": now_date.weekday(),
        "clock_weekday_label": WEEKDAY_LABELS[now_date.weekday()],
        "clock_iso_week": [iso_year, iso_week],
        "labs": labs_payload,
        "coordinators": [
            {
                "coordinator_id": c.coordinator_id,
                "full_name": c.full_name,
                "email": "" if redact_emails else c.email,
                "role": c.role.value,
                "assigned_lab_id": c.assigned_lab_id,
            }
            for c in coordinators
        ],
        "assistants": assistants_payload,
        "students": students_payload,
        "shifts": [serialize_shift(s) for s in all_shifts],
        "machines": [serialize_machine(m) for m in all_machines],
        "reservations": [serialize_reservation(r, now) for r in all_reservations],
        "attendance_records": [
            serialize_attendance(rec, attendance_shift(container, rec)) for rec in attendance_records
        ],
        "tariff_policy": tariff_payload,
        "closures": closures_payload,
        "notifications": [
            {
                "index": idx + 1,
                "recipient_id": n.recipient_id,
                "subject": n.subject,
                "body": n.body,
            }
            for idx, n in enumerate(visible_notifications)
        ],
        "metrics": {
            "total_labs": len(labs),
            "open_labs_now": open_labs_now,
            "total_machines": len(all_machines),
            "in_service_machines": total_in_service,
            "out_of_service_machines": total_out_of_service,
            "active_reservations_now": active_reservations,
            "eligible_no_shows_now": eligible_no_shows,
            "weekly_reservation_hours": decimal_to_float(total_weekly_res_hours),
            "weekly_shift_hours": decimal_to_float(total_weekly_shift_hours),
        },
    }


def next_shift_id(container: AppContainer | None = None, now_date: date | None = None) -> str:
    """Generate a collision-free UUID-based shift identifier."""
    del container, now_date
    return f"SH-{uuid.uuid4().hex[:12].upper()}"


def next_reservation_id(container: AppContainer | None = None) -> str:
    """Generate a collision-free UUID-based reservation identifier."""
    del container
    return f"RES-{uuid.uuid4().hex[:12].upper()}"


def next_attendance_id(container: AppContainer | None = None, now_date: date | None = None) -> str:
    """Generate a collision-free UUID-based attendance record identifier."""
    del container, now_date
    return f"AR-{uuid.uuid4().hex[:12].upper()}"


def parse_date(raw: Any, field_name: str) -> date:
    """Parse an ISO YYYY-MM-DD date string."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"'{field_name}' must be an ISO date string (YYYY-MM-DD).")
    return date.fromisoformat(raw.strip())


def parse_time(raw: Any, field_name: str) -> time:
    """Parse an ISO HH:MM time string."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"'{field_name}' must be a time string (HH:MM).")
    return time.fromisoformat(raw.strip())


class CompuLabRuntime:
    """Thread-safe state holder for the Flask web application.

    Owns the persistence store (SQLite file by default, PostgreSQL when
    ``database_url`` is a ``postgresql://`` URL) and the wired container.
    """

    def __init__(
        self,
        frontend_dir: Path | None = None,
        db_path: Path | str | None = None,
        use_real_clock: bool = False,
        *,
        database_url: str | None = None,
        seed: bool = True,
        demo_staff: bool = False,
        store: PersistenceStore | None = None,
        store_options: dict[str, Any] | None = None,
    ) -> None:
        self.lock = threading.RLock()
        self._db_path: Path | str = db_path if db_path is not None else DEFAULT_DB_PATH
        self._use_real_clock = use_real_clock
        self._demo_staff = demo_staff
        self.store: PersistenceStore = store or open_store(
            database_url, self._db_path, **(store_options or {})
        )
        self.container: AppContainer = create_persistent_container(
            self.store,
            use_real_clock=self._use_real_clock,
            seed=seed,
            demo_staff=self._demo_staff,
        )
        self.frontend_dir = frontend_dir or DEFAULT_FRONTEND_DIR

    @property
    def backend(self) -> str:
        return self.store.backend

    def reset(self) -> AppContainer:
        """Reset the persistent store to the seeded demo state."""
        with self.lock:
            self.container = create_persistent_container(
                self.store,
                reset=True,
                use_real_clock=self._use_real_clock,
                demo_staff=self._demo_staff,
            )
            return self.container

    def sync_shared_state(self) -> None:
        """Refresh caches another worker may have changed (shared databases only)."""
        if not self.store.shared:
            return
        with self.lock:
            refresh_shared_state(self.container)
