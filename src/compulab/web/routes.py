"""Flask Blueprint defining all CompuLab /api/* endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta
from http import HTTPStatus
import json
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request

from compulab.application.dtos import (
    AdminCloseAttendanceCommand,
    AssignShiftCommand,
    CancelReservationCommand,
    ChangeMachineStatusCommand,
    CheckInCommand,
    CheckInReservationCommand,
    CheckOutCommand,
    CloseMonthCommand,
    CompleteReservationCommand,
    ReserveMachineCommand,
)
from compulab.domain.exceptions import DomainError
from compulab.web.auth import authenticate_user, issue_auth_token, verify_auth_token
from compulab.web.config import Settings
from compulab.web.seed import ensure_real_schedules, settle_expired_reservations
from compulab.web.serializers import (
    ERROR_MAPPING,
    CompuLabRuntime,
    attendance_shift,
    build_state_payload,
    next_attendance_id,
    next_reservation_id,
    next_shift_id,
    parse_date,
    parse_time,
    serialize_attendance,
    serialize_closure,
    serialize_machine,
    serialize_reservation,
    serialize_shift,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _get_runtime() -> CompuLabRuntime:
    return current_app.config["COMPULAB_RUNTIME"]


def _get_settings() -> Settings:
    return current_app.config["COMPULAB_SETTINGS"]


def _json_error(status: int, message: str, code: str) -> tuple[Response, int]:
    return jsonify({"error": message, "code": code}), status


def _extract_bearer_token(allow_query_param: bool = False) -> tuple[str | None, bool]:
    """Return ``(token, was_provided)`` from Authorization header or optional query param."""
    auth_header = request.headers.get("Authorization")
    if auth_header is not None:
        parts = auth_header.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip(), True
        return None, True
    if allow_query_param:
        query_token = request.args.get("token", "").strip()
        if query_token:
            return query_token, True
    return None, False


def _require_auth(
    allow_query_param: bool = False,
) -> tuple[tuple[str, str] | None, tuple[Response, int] | None]:
    """Require a valid signed Bearer token and return ``((role, persona_id), None)``."""
    token, _ = _extract_bearer_token(allow_query_param=allow_query_param)
    if not token:
        return None, _json_error(
            int(HTTPStatus.UNAUTHORIZED),
            "Authentication required. Provide an Authorization: Bearer <token> header.",
            "UNAUTHORIZED",
        )
    claims = verify_auth_token(_get_settings().secret_key, token)
    if claims is None:
        return None, _json_error(
            int(HTTPStatus.UNAUTHORIZED),
            "Invalid or expired authentication token.",
            "UNAUTHORIZED",
        )
    return (claims["role"], claims["persona_id"]), None


def _optional_auth() -> tuple[tuple[str, str] | None, tuple[Response, int] | None]:
    """Return ``((role, persona_id), None)`` if a valid token was sent, ``(None, None)`` if none."""
    token, was_provided = _extract_bearer_token(allow_query_param=False)
    if not was_provided:
        return None, None
    if not token:
        return None, _json_error(
            int(HTTPStatus.UNAUTHORIZED),
            "Malformed Authorization header.",
            "UNAUTHORIZED",
        )
    claims = verify_auth_token(_get_settings().secret_key, token)
    if claims is None:
        return None, _json_error(
            int(HTTPStatus.UNAUTHORIZED),
            "Invalid or expired authentication token.",
            "UNAUTHORIZED",
        )
    return (claims["role"], claims["persona_id"]), None


def _check_impersonation(
    supplied: str, persona_id: str, field_name: str
) -> tuple[Response, int] | None:
    """Reject requests whose body tries to act as a different persona than the token owner."""
    if supplied and supplied != persona_id:
        return _json_error(
            int(HTTPStatus.FORBIDDEN),
            f"'{field_name}' ({supplied}) does not match authenticated user ({persona_id}).",
            "AUTHORIZATION_ERROR",
        )
    return None


def _domain_error(exc: DomainError) -> tuple[Response, int]:
    status, code = ERROR_MAPPING.get(type(exc), (int(HTTPStatus.BAD_REQUEST), "DOMAIN_ERROR"))
    return _json_error(status, str(exc), code)


def _read_json_body() -> dict[str, Any]:
    raw_bytes = request.get_data()
    if not raw_bytes or not raw_bytes.strip():
        return {}
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Request body must be valid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("JSON body must be an object.")
    return parsed


def _parse_int_field(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid integer.")
    return int(value)


def _parse_bool_field(body: dict[str, Any], name: str, default: bool = False) -> bool:
    """Read an optional JSON boolean; anything else ("false", 0, null...) is rejected."""
    if name not in body:
        return default
    value = body[name]
    if not isinstance(value, bool):
        raise ValueError(f"'{name}' must be a JSON boolean (true or false).")
    return value


@api_bp.get("/state")
def get_state() -> tuple[Response, int]:
    """Return the complete state snapshot of the system (scoped to the authenticated viewer)."""
    auth, err = _optional_auth()
    if err is not None:
        return err
    viewer_role = auth[0] if auth is not None else None
    viewer_persona_id = auth[1] if auth is not None else None

    runtime = _get_runtime()
    with runtime.lock:
        settle_expired_reservations(runtime.container)
        payload = build_state_payload(
            runtime.container,
            viewer_persona_id=viewer_persona_id,
            viewer_role=viewer_role,
        )
    return jsonify(payload), int(HTTPStatus.OK)


@api_bp.get("/payroll/export")
def export_payroll() -> Response | tuple[Response, int]:
    """Download the exported Becas payroll CSV file for a closed month."""
    auth, err = _require_auth(allow_query_param=True)
    if err is not None:
        return err
    assert auth is not None
    role, _persona_id = auth
    if role != "support":
        return _json_error(
            int(HTTPStatus.FORBIDDEN),
            "Only a support coordinator may export monthly payroll files.",
            "AUTHORIZATION_ERROR",
        )

    try:
        year = int(request.args.get("year", ""))
        month = int(request.args.get("month", ""))
    except (TypeError, ValueError):
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "Query parameters 'year' and 'month' must be integers.",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        artifact = c.exported_artifacts.get((year, month))
        if artifact is None:
            closure = c.closure_repo.get_by_month(year, month)
            if closure is not None:
                # Another worker closed the month or the process restarted: the CSV is
                # regenerated from the stored (immutable) closure through the export port.
                artifact = c.exporter.export_monthly_payroll(
                    year=closure.year,
                    month=closure.month,
                    lines=closure.lines,
                    total_payout=closure.total_payout,
                )
                c.exported_artifacts[(year, month)] = artifact

    if artifact is None:
        return _json_error(
            int(HTTPStatus.NOT_FOUND),
            f"No exported payroll artifact found for {year:04d}-{month:02d}.",
            "NOT_FOUND",
        )

    csv_bytes = artifact.content.encode("utf-8")
    return Response(
        csv_bytes,
        status=int(HTTPStatus.OK),
        headers={
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f'attachment; filename="{artifact.filename}"',
        },
    )


@api_bp.post("/shifts/assign")
def assign_shift() -> tuple[Response, int]:
    """Assign an assistant to a laboratory shift (CU-04)."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
        day_date = parse_date(body.get("day_date"), "day_date")
        start_time = parse_time(body.get("start_time"), "start_time")
        end_time = parse_time(body.get("end_time"), "end_time")
        supplied_coordinator_id = str(body.get("coordinator_id", "")).strip()
        lab_id = str(body.get("lab_id", "")).strip()
        assistant_id = str(body.get("assistant_id", "")).strip()
        override = _parse_bool_field(body, "assistant_accepted_override")
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    imp_err = _check_impersonation(supplied_coordinator_id, persona_id, "coordinator_id")
    if imp_err is not None:
        return imp_err
    coordinator_id = supplied_coordinator_id or persona_id

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        raw_shift_id = body.get("shift_id")
        shift_id = (
            str(raw_shift_id).strip()
            if isinstance(raw_shift_id, str) and raw_shift_id.strip()
            else next_shift_id(c, c.clock.now().date())
        )
        if c.shift_repo.get_by_id(shift_id) is not None:
            return _json_error(
                int(HTTPStatus.CONFLICT), f"Shift {shift_id} already exists.", "INVARIANT_VIOLATION"
            )
        cmd = AssignShiftCommand(
            shift_id=shift_id,
            coordinator_id=coordinator_id,
            lab_id=lab_id,
            assistant_id=assistant_id,
            day_date=day_date,
            start_time=start_time,
            end_time=end_time,
            assistant_accepted_override=override,
        )
        try:
            result = c.assign_shift_uc.execute(cmd)
        except DomainError as exc:
            return _domain_error(exc)
        c.known_shift_dates.add(day_date)
        if c.db is not None:
            c.db.set_meta(
                "known_shift_dates",
                sorted(d.isoformat() for d in c.known_shift_dates),
            )
        return jsonify({"shift": serialize_shift(result.shift)}), int(HTTPStatus.CREATED)


@api_bp.post("/reservations")
def create_reservation() -> tuple[Response, int]:
    """Create a student workstation reservation (CU-09)."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
        day_date = parse_date(body.get("day_date"), "day_date")
        start_time = parse_time(body.get("start_time"), "start_time")
        end_time = parse_time(body.get("end_time"), "end_time")
        lab_id = str(body.get("lab_id", "")).strip()
        machine_id = str(body.get("machine_id", "")).strip()
        supplied_student_id = str(body.get("student_id", "")).strip()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    imp_err = _check_impersonation(supplied_student_id, persona_id, "student_id")
    if imp_err is not None:
        return imp_err
    student_id = supplied_student_id or persona_id

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        settle_expired_reservations(c)
        if getattr(runtime, "_use_real_clock", False) and getattr(runtime, "_demo_staff", False):
            ensure_real_schedules(c, day_date, days=1)
        raw_res_id = body.get("reservation_id")
        reservation_id = (
            str(raw_res_id).strip()
            if isinstance(raw_res_id, str) and raw_res_id.strip()
            else next_reservation_id(c)
        )
        if c.reservation_repo.get_by_id(reservation_id) is not None:
            return _json_error(
                int(HTTPStatus.CONFLICT),
                f"Reservation {reservation_id} already exists.",
                "INVARIANT_VIOLATION",
            )
        cmd = ReserveMachineCommand(
            reservation_id=reservation_id,
            lab_id=lab_id,
            machine_id=machine_id,
            student_id=student_id,
            day_date=day_date,
            start_time=start_time,
            end_time=end_time,
        )
        try:
            result = c.reserve_machine_uc.execute(cmd)
        except DomainError as exc:
            return _domain_error(exc)
        now = c.clock.now()
        return (
            jsonify({"reservation": serialize_reservation(result.reservation, now)}),
            int(HTTPStatus.CREATED),
        )


@api_bp.post("/reservations/release-noshows")
def release_noshows() -> tuple[Response, int]:
    """Release all ACTIVE reservations whose 15-minute grace window has elapsed."""
    try:
        _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    runtime = _get_runtime()
    with runtime.lock:
        result = runtime.container.release_noshows_uc.execute()
        return (
            jsonify(
                {
                    "released_reservation_ids": list(result.released_reservation_ids),
                    "released_count": result.released_count,
                }
            ),
            int(HTTPStatus.OK),
        )


@api_bp.post("/reservations/checkin")
def checkin_reservation() -> tuple[Response, int]:
    """Check in an ACTIVE reservation via ManageReservationUseCase."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    supplied_actor_id = str(body.get("actor_id", "")).strip()
    imp_err = _check_impersonation(supplied_actor_id, persona_id, "actor_id")
    if imp_err is not None:
        return imp_err

    reservation_id = str(body.get("reservation_id", "")).strip()
    if not reservation_id:
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'reservation_id' is required.",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        settle_expired_reservations(c)
        try:
            result = c.manage_reservation_uc.check_in(
                CheckInReservationCommand(reservation_id=reservation_id, actor_id=persona_id)
            )
        except DomainError as exc:
            return _domain_error(exc)
        return (
            jsonify({"reservation": serialize_reservation(result.reservation, c.clock.now())}),
            int(HTTPStatus.OK),
        )


@api_bp.post("/reservations/cancel")
def cancel_reservation() -> tuple[Response, int]:
    """Cancel an ACTIVE reservation via ManageReservationUseCase."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    supplied_actor_id = str(body.get("actor_id", "")).strip()
    imp_err = _check_impersonation(supplied_actor_id, persona_id, "actor_id")
    if imp_err is not None:
        return imp_err

    reservation_id = str(body.get("reservation_id", "")).strip()
    if not reservation_id:
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'reservation_id' is required.",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        settle_expired_reservations(c)
        try:
            result = c.manage_reservation_uc.cancel(
                CancelReservationCommand(reservation_id=reservation_id, actor_id=persona_id)
            )
        except DomainError as exc:
            return _domain_error(exc)
        return (
            jsonify({"reservation": serialize_reservation(result.reservation, c.clock.now())}),
            int(HTTPStatus.OK),
        )


@api_bp.post("/reservations/complete")
def complete_reservation() -> tuple[Response, int]:
    """Mark a checked-in reservation as completed via ManageReservationUseCase."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    supplied_actor_id = str(body.get("actor_id", "")).strip()
    imp_err = _check_impersonation(supplied_actor_id, persona_id, "actor_id")
    if imp_err is not None:
        return imp_err

    reservation_id = str(body.get("reservation_id", "")).strip()
    if not reservation_id:
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'reservation_id' is required.",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        settle_expired_reservations(c)
        try:
            result = c.manage_reservation_uc.complete(
                CompleteReservationCommand(reservation_id=reservation_id, actor_id=persona_id)
            )
        except DomainError as exc:
            return _domain_error(exc)
        return (
            jsonify({"reservation": serialize_reservation(result.reservation, c.clock.now())}),
            int(HTTPStatus.OK),
        )


@api_bp.post("/machines/toggle-status")
def toggle_machine_status() -> tuple[Response, int]:
    """Toggle a workstation between IN_SERVICE and OUT_OF_SERVICE (statement 4.2)."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    machine_id = str(body.get("machine_id", "")).strip()
    supplied_actor_id = str(body.get("actor_id", "")).strip()
    imp_err = _check_impersonation(supplied_actor_id, persona_id, "actor_id")
    if imp_err is not None:
        return imp_err
    actor_id = supplied_actor_id or persona_id
    if not machine_id:
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'machine_id' is required.",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        # Release overdue no-shows and settle ended shifts first, so only reservations
        # still pending remain ACTIVE and the on-duty check sees the current shifts.
        settle_expired_reservations(c)
        before_notif_count = len(getattr(c.notifications, "sent", []))
        try:
            result = c.change_machine_status_uc.execute(
                ChangeMachineStatusCommand(machine_id=machine_id, actor_id=actor_id)
            )
        except DomainError as exc:
            return _domain_error(exc)
        sent_after = getattr(c.notifications, "sent", [])
        new_notifications = [
            {"recipient_id": n.recipient_id, "subject": n.subject, "body": n.body}
            for n in sent_after[before_notif_count:]
        ]
        return (
            jsonify(
                {
                    "machine": serialize_machine(result.machine),
                    "cancelled_reservation_ids": list(result.cancelled_reservation_ids),
                    "notifications": new_notifications,
                }
            ),
            int(HTTPStatus.OK),
        )


@api_bp.post("/payroll/close")
def close_payroll_month() -> tuple[Response, int]:
    """Consolidate monthly attendance, export Becas CSV, and freeze closure (CU-12)."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    try:
        year = _parse_int_field(body.get("year"))
        month = _parse_int_field(body.get("month"))
    except (TypeError, ValueError):
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'year' and 'month' must be valid integers.",
            "INVALID_REQUEST",
        )

    supplied_coordinator_id = str(body.get("coordinator_id", "")).strip()
    imp_err = _check_impersonation(supplied_coordinator_id, persona_id, "coordinator_id")
    if imp_err is not None:
        return imp_err
    coordinator_id = supplied_coordinator_id or persona_id

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        # Shifts of the month that ended without check-in become UNCOVERED before the
        # month is frozen (a closed month is never corrected afterwards).
        settle_expired_reservations(c)
        before_notif_count = len(getattr(c.notifications, "sent", []))
        cmd = CloseMonthCommand(
            year=year,
            month=month,
            coordinator_id=coordinator_id,
        )
        try:
            result = c.close_month_uc.execute(cmd)
        except DomainError as exc:
            return _domain_error(exc)

        c.closed_months.append((year, month))
        c.exported_artifacts[(year, month)] = result.export_artifact
        if c.db is not None:
            c.db.set_meta("closed_months", [list(pair) for pair in c.closed_months])
        sent_after = getattr(c.notifications, "sent", [])
        new_notifications = [
            {
                "recipient_id": n.recipient_id,
                "subject": n.subject,
                "body": n.body,
            }
            for n in sent_after[before_notif_count:]
        ]
        return (
            jsonify(
                {
                    "closure": serialize_closure(
                        result.closure,
                        csv_content=result.export_artifact.content,
                        filename=result.export_artifact.filename,
                    ),
                    "export_artifact": {
                        "reference": result.export_artifact.reference,
                        "filename": result.export_artifact.filename,
                        "content_type": result.export_artifact.content_type,
                        "content": result.export_artifact.content,
                    },
                    "notifications": new_notifications,
                }
            ),
            int(HTTPStatus.OK),
        )


@api_bp.post("/attendance/mark")
def mark_attendance() -> tuple[Response, int]:
    """Record assistant shift check-in or check-out at the current clock time."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    supplied_assistant_id = str(body.get("assistant_id", "")).strip()
    imp_err = _check_impersonation(supplied_assistant_id, persona_id, "assistant_id")
    if imp_err is not None:
        return imp_err
    assistant_id = supplied_assistant_id or persona_id
    shift_id = str(body.get("shift_id", "")).strip()
    action = str(body.get("action", "")).strip().lower()

    if action not in ("checkin", "checkout"):
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'action' must be 'checkin' or 'checkout'.",
            "INVALID_REQUEST",
        )
    if action == "checkin" and not shift_id:
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'shift_id' is required for checkin.",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        # A shift that already ended without check-in turns UNCOVERED here first.
        settle_expired_reservations(c)
        try:
            if action == "checkin":
                result = c.record_attendance_uc.check_in(
                    CheckInCommand(
                        record_id=next_attendance_id(c, c.clock.now().date()),
                        assistant_id=assistant_id,
                        shift_id=shift_id,
                    )
                )
            else:
                result = c.record_attendance_uc.check_out(
                    CheckOutCommand(assistant_id=assistant_id, shift_id=shift_id or None)
                )
        except DomainError as exc:
            return _domain_error(exc)

        record = result.record
        c.known_attendance_months.add((record.check_in.year, record.check_in.month))
        if record.check_out is not None:
            c.known_attendance_months.add((record.check_out.year, record.check_out.month))
        if c.db is not None:
            c.db.set_meta(
                "known_attendance_months",
                [list(pair) for pair in sorted(c.known_attendance_months)],
            )
        status = HTTPStatus.CREATED if action == "checkin" else HTTPStatus.OK
        return (
            jsonify({"attendance": serialize_attendance(record, attendance_shift(c, record))}),
            int(status),
        )


@api_bp.post("/attendance/admin-close")
def admin_close_attendance() -> tuple[Response, int]:
    """Administratively close a forgotten open attendance record (coordinator only)."""
    auth, err = _require_auth()
    if err is not None:
        return err
    assert auth is not None
    _role, persona_id = auth

    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    supplied_coordinator_id = str(body.get("coordinator_id", "")).strip()
    imp_err = _check_impersonation(supplied_coordinator_id, persona_id, "coordinator_id")
    if imp_err is not None:
        return imp_err

    record_id = str(body.get("record_id", "")).strip()
    reason = str(body.get("reason", "")).strip()
    raw_checkout = body.get("check_out_time")
    if not record_id or not reason or not isinstance(raw_checkout, str) or not raw_checkout.strip():
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'record_id', 'check_out_time', and 'reason' are required.",
            "INVALID_REQUEST",
        )
    try:
        check_out_dt = datetime.fromisoformat(raw_checkout.strip())
    except ValueError:
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'check_out_time' must be a valid ISO datetime (YYYY-MM-DDTHH:MM).",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        try:
            result = c.record_attendance_uc.admin_close_open_record(
                AdminCloseAttendanceCommand(
                    record_id=record_id,
                    coordinator_id=persona_id,
                    check_out_time=check_out_dt,
                    reason=reason,
                )
            )
        except DomainError as exc:
            return _domain_error(exc)

        record = result.record
        c.known_attendance_months.add((record.check_in.year, record.check_in.month))
        if record.check_out is not None:
            c.known_attendance_months.add((record.check_out.year, record.check_out.month))
        if c.db is not None:
            c.db.set_meta(
                "known_attendance_months",
                [list(pair) for pair in sorted(c.known_attendance_months)],
            )
        return (
            jsonify({"attendance": serialize_attendance(record, attendance_shift(c, record))}),
            int(HTTPStatus.OK),
        )


@api_bp.post("/clock/advance")
def advance_clock() -> tuple[Response, int]:
    """Advance the simulated clock by relative deltas or set it to an exact ISO datetime."""
    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    runtime = _get_runtime()
    with runtime.lock:
        c = runtime.container
        if not (callable(getattr(c.clock, "advance", None)) and callable(getattr(c.clock, "set_time", None))):
            return _json_error(
                int(HTTPStatus.CONFLICT),
                "This deployment uses the real system clock; it cannot be advanced or set.",
                "CLOCK_NOT_SIMULATED",
            )
        if "iso_datetime" in body and body["iso_datetime"]:
            raw_iso = body["iso_datetime"]
            if not isinstance(raw_iso, str):
                return _json_error(
                    int(HTTPStatus.BAD_REQUEST),
                    "'iso_datetime' must be a valid ISO datetime (YYYY-MM-DDTHH:MM).",
                    "INVALID_REQUEST",
                )
            try:
                new_dt = datetime.fromisoformat(raw_iso.strip())
            except ValueError:
                return _json_error(
                    int(HTTPStatus.BAD_REQUEST),
                    "'iso_datetime' must be a valid ISO datetime (YYYY-MM-DDTHH:MM).",
                    "INVALID_REQUEST",
                )
            c.clock.set_time(new_dt)
        else:
            try:
                minutes = _parse_int_field(body.get("minutes", 0))
                hours = _parse_int_field(body.get("hours", 0))
                days = _parse_int_field(body.get("days", 0))
            except (TypeError, ValueError):
                return _json_error(
                    int(HTTPStatus.BAD_REQUEST),
                    "'minutes', 'hours', and 'days' must be integers.",
                    "INVALID_REQUEST",
                )
            if minutes == 0 and hours == 0 and days == 0:
                return _json_error(
                    int(HTTPStatus.BAD_REQUEST),
                    "Provide non-zero 'minutes'/'hours'/'days' or 'iso_datetime'.",
                    "INVALID_REQUEST",
                )
            new_dt = c.clock.advance(timedelta(days=days, hours=hours, minutes=minutes))

        return (
            jsonify(
                {
                    "clock": new_dt.isoformat(timespec="seconds"),
                    "clock_display": new_dt.strftime("%Y-%m-%d %H:%M"),
                }
            ),
            int(HTTPStatus.OK),
        )


@api_bp.post("/reset")
def reset_state() -> tuple[Response, int]:
    """Reset the in-memory runtime container back to the seeded initial state."""
    try:
        _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    runtime = _get_runtime()
    with runtime.lock:
        container = runtime.reset()
        clock_str = container.clock.now().isoformat(timespec="seconds")
    return jsonify({"status": "reset", "clock": clock_str}), int(HTTPStatus.OK)


@api_bp.post("/auth/login")
def login() -> tuple[Response, int]:
    """Authenticate a user by institutional ID or email and password."""
    try:
        body = _read_json_body()
    except ValueError as exc:
        return _json_error(int(HTTPStatus.BAD_REQUEST), str(exc), "INVALID_REQUEST")

    identifier = str(body.get("identifier", "")).strip()
    password = str(body.get("password", ""))
    if not identifier or not password:
        return _json_error(
            int(HTTPStatus.BAD_REQUEST),
            "'identifier' and 'password' are required.",
            "INVALID_REQUEST",
        )

    runtime = _get_runtime()
    with runtime.lock:
        user = authenticate_user(runtime.container, identifier, password)

    if user is None:
        return _json_error(
            int(HTTPStatus.UNAUTHORIZED),
            "Invalid ID/email or password.",
            "AUTHENTICATION_FAILED",
        )

    token = issue_auth_token(_get_settings().secret_key, user.role, user.persona_id)
    return (
        jsonify(
            {
                "role": user.role,
                "persona_id": user.persona_id,
                "full_name": user.full_name,
                "token": token,
            }
        ),
        int(HTTPStatus.OK),
    )
