"""Integration tests for the CompuLab Flask web API and SPA static serving."""

from __future__ import annotations

from contextlib import closing
import importlib.util
from pathlib import Path
import tempfile
import unittest

HAS_FLASK = importlib.util.find_spec("flask") is not None

if HAS_FLASK:
    from compulab.web.app import create_app


@unittest.skipUnless(HAS_FLASK, "Flask not installed")
class WebApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app(db_path=":memory:")
        self.addCleanup(self.app.config["COMPULAB_RUNTIME"].store.close)
        self.client = self.app.test_client()

    def _auth_headers(self, identifier: str, client=None) -> dict[str, str]:  # type: ignore[no-untyped-def]
        c = client or self.client
        resp = c.post(
            "/api/auth/login",
            json={"identifier": identifier, "password": "compulab123"},
        )
        self.assertEqual(resp.status_code, 200, f"Login failed for {identifier}: {resp.get_json()}")
        token = resp.get_json()["token"]
        return {"Authorization": f"Bearer {token}"}

    def test_get_state_returns_seeded_snapshot_with_no_store_header(self) -> None:
        resp = self.client.get("/api/state")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Cache-Control"), "no-store")
        data = resp.get_json()
        self.assertEqual(data["clock"], "2026-11-01T08:30:00")
        self.assertEqual(data["clock_display"], "2026-11-01 08:30")
        self.assertEqual(data["clock_iso_week"], [2026, 44])
        self.assertEqual(data["metrics"]["total_labs"], 4)
        self.assertEqual(data["metrics"]["total_machines"], 94)
        # Anonymous viewer receives no private notifications and redacted emails.
        self.assertEqual(data["notifications"], [])
        self.assertTrue(all(s["email"] == "" for s in data["students"]))
        # RES-101 (08:00, no check-in) is past its 15-minute grace at 08:30, and SH-101 has no
        # assistant check-in yet, so A8 cancels RES-101 by system instead of blaming the student.
        self.assertEqual(data["metrics"]["eligible_no_shows_now"], 0)
        res_101 = next(r for r in data["reservations"] if r["reservation_id"] == "RES-101")
        self.assertEqual(res_101["status"], "CANCELLED_BY_SYSTEM")
        student_state = self.client.get(
            "/api/state", headers=self._auth_headers("202401005")
        ).get_json()
        self.assertTrue(
            any(
                n["recipient_id"] == "202401005"
                and n["subject"] == "Reserva cancelada: turno sin asistente"
                for n in student_state["notifications"]
            )
        )
        # 11 November shifts + SH-OCT-08 (2026-10-25), the October shift behind
        # attendance ATT-1008, which falls inside the 7-day look-back window.
        self.assertEqual(len(data["shifts"]), 12)
        self.assertEqual(len(data["reservations"]), 4)
        self.assertEqual(len(data["attendance_records"]), 18)

    def test_cors_preflight_and_headers_for_vite_origins(self) -> None:
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            preflight = self.client.options("/api/state", headers={"Origin": origin})
            self.assertEqual(preflight.status_code, 204)
            self.assertEqual(preflight.headers.get("Access-Control-Allow-Origin"), origin)
            self.assertIn("GET", preflight.headers.get("Access-Control-Allow-Methods", ""))
            self.assertIn("POST", preflight.headers.get("Access-Control-Allow-Methods", ""))
            self.assertIn("Content-Type", preflight.headers.get("Access-Control-Allow-Headers", ""))
            self.assertIn("Authorization", preflight.headers.get("Access-Control-Allow-Headers", ""))
            self.assertEqual(
                preflight.headers.get("Access-Control-Expose-Headers"),
                "Content-Disposition",
            )

        disallowed = self.client.get("/api/state", headers={"Origin": "http://evil.example"})
        self.assertEqual(disallowed.status_code, 200)
        self.assertIsNone(disallowed.headers.get("Access-Control-Allow-Origin"))

    def test_unmatched_api_route_returns_json_404_never_html(self) -> None:
        resp = self.client.get("/api/does-not-exist")
        self.assertEqual(resp.status_code, 404)
        data = resp.get_json()
        self.assertEqual(data["code"], "NOT_FOUND")
        self.assertIn("error", data)

    def test_client_supplied_ids_never_overwrite_existing_records(self) -> None:
        shift = self.client.post(
            "/api/shifts/assign",
            headers=self._auth_headers("C-C1"),
            json={
                "shift_id": "SH-110",
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-09",
                "start_time": "08:00",
                "end_time": "10:00",
            },
        )
        self.assertEqual(shift.status_code, 409)
        reservation = self.client.post(
            "/api/reservations",
            headers=self._auth_headers("202401001"),
            json={
                "reservation_id": "RES-103",
                "lab_id": "LAB-C1",
                "machine_id": "M-C1-02",
                "student_id": "202401001",
                "day_date": "2026-11-02",
                "start_time": "08:00",
                "end_time": "10:00",
            },
        )
        self.assertEqual(reservation.status_code, 409)
        state = self.client.get("/api/state").get_json()
        sh_110 = next(s for s in state["shifts"] if s["shift_id"] == "SH-110")
        self.assertEqual((sh_110["lab_id"], sh_110["assistant_id"]), ("LAB-SJ2", "A-03"))
        res_103 = next(r for r in state["reservations"] if r["reservation_id"] == "RES-103")
        self.assertEqual(res_103["student_id"], "202401003")

    def test_malformed_and_non_object_json_return_400(self) -> None:
        headers = self._auth_headers("C-C1")
        bad_json = self.client.post(
            "/api/shifts/assign",
            headers=headers,
            data="{invalid",
            content_type="application/json",
        )
        self.assertEqual(bad_json.status_code, 400)
        self.assertEqual(bad_json.get_json()["code"], "INVALID_REQUEST")

        non_obj = self.client.post(
            "/api/shifts/assign", headers=headers, json=["not", "an", "object"]
        )
        self.assertEqual(non_obj.status_code, 400)
        self.assertEqual(non_obj.get_json()["code"], "INVALID_REQUEST")

    def test_assign_shift_success_and_error_mappings(self) -> None:
        c1_headers = self._auth_headers("C-C1")
        c2_headers = self._auth_headers("C-C2")
        sup_headers = self._auth_headers("C-SUP")

        # Success (auto-generated UUID shift_id)
        ok = self.client.post(
            "/api/shifts/assign",
            headers=c1_headers,
            json={
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-02",
                "start_time": "13:00",
                "end_time": "17:00",
            },
        )
        self.assertEqual(ok.status_code, 201)
        shift = ok.get_json()["shift"]
        self.assertTrue(shift["shift_id"].startswith("SH-"))
        self.assertEqual(shift["status"], "SCHEDULED")
        self.assertEqual(shift["duration_hours"], 4.0)

        # Wrong lab coordinator -> 403 AUTHORIZATION_ERROR
        forbidden = self.client.post(
            "/api/shifts/assign",
            headers=c2_headers,
            json={
                "coordinator_id": "C-C2",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-04",
                "start_time": "13:00",
                "end_time": "17:00",
            },
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden.get_json()["code"], "AUTHORIZATION_ERROR")

        # Inactive assistant -> 409 INACTIVE_ASSISTANT
        inactive = self.client.post(
            "/api/shifts/assign",
            headers=sup_headers,
            json={
                "coordinator_id": "C-SUP",
                "lab_id": "LAB-C1",
                "assistant_id": "A-INACTIVE",
                "day_date": "2026-11-03",
                "start_time": "08:00",
                "end_time": "12:00",
            },
        )
        self.assertEqual(inactive.status_code, 409)
        self.assertEqual(inactive.get_json()["code"], "INACTIVE_ASSISTANT")

        # Overlap -> 409 OVERLAP_ERROR
        overlap = self.client.post(
            "/api/shifts/assign",
            headers=c1_headers,
            json={
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-02",
                "start_time": "14:00",
                "end_time": "16:00",
            },
        )
        self.assertEqual(overlap.status_code, 409)
        self.assertEqual(overlap.get_json()["code"], "OVERLAP_ERROR")

        # Weekly cap exceeded (A-01 already has 8h + 4h = 12h in week 45) -> 409 WEEKLY_CAP_EXCEEDED
        cap_exceeded = self.client.post(
            "/api/shifts/assign",
            headers=c1_headers,
            json={
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-04",
                "start_time": "13:00",
                "end_time": "17:00",
            },
        )
        self.assertEqual(cap_exceeded.status_code, 409)
        self.assertEqual(cap_exceeded.get_json()["code"], "WEEKLY_CAP_EXCEEDED")

        # Outside availability without override (A-02 has 7h/16h in week 45, no Tue availability) -> 409 AVAILABILITY_REJECTED
        unavail = self.client.post(
            "/api/shifts/assign",
            headers=c2_headers,
            json={
                "coordinator_id": "C-C2",
                "lab_id": "LAB-C2",
                "assistant_id": "A-02",
                "day_date": "2026-11-03",
                "start_time": "08:00",
                "end_time": "12:00",
            },
        )
        self.assertEqual(unavail.status_code, 409)
        self.assertEqual(unavail.get_json()["code"], "AVAILABILITY_REJECTED")

    def test_reservations_lifecycle_noshows_checkin_cancel(self) -> None:
        s1_headers = self._auth_headers("202401001")
        s2_headers = self._auth_headers("202401002")
        s4_headers = self._auth_headers("202401004")
        a2_headers = self._auth_headers("A-02")

        # Create reservation
        created = self.client.post(
            "/api/reservations",
            headers=s1_headers,
            json={
                "student_id": "202401001",
                "lab_id": "LAB-C1",
                "machine_id": "M-C1-02",
                "day_date": "2026-11-01",
                "start_time": "09:00",
                "end_time": "11:00",
            },
        )
        self.assertEqual(created.status_code, 201)
        res = created.get_json()["reservation"]
        self.assertTrue(res["reservation_id"].startswith("RES-"))
        self.assertEqual(res["status"], "ACTIVE")

        # Out of service machine -> 409 MACHINE_UNAVAILABLE
        broken = self.client.post(
            "/api/reservations",
            headers=s1_headers,
            json={
                "student_id": "202401001",
                "lab_id": "LAB-C1",
                "machine_id": "M-C1-04",
                "day_date": "2026-11-01",
                "start_time": "09:00",
                "end_time": "10:00",
            },
        )
        self.assertEqual(broken.status_code, 409)
        self.assertEqual(broken.get_json()["code"], "MACHINE_UNAVAILABLE")

        # Release no-shows: RES-101 was already settled automatically, nothing left
        released = self.client.post("/api/reservations/release-noshows", json={})
        self.assertEqual(released.status_code, 200)
        self.assertEqual(released.get_json()["released_reservation_ids"], [])
        self.assertEqual(released.get_json()["released_count"], 0)

        # Check-in RES-102 by on-duty LAB-C2 assistant A-02
        checkin = self.client.post(
            "/api/reservations/checkin",
            headers=a2_headers,
            json={"reservation_id": "RES-102"},
        )
        self.assertEqual(checkin.status_code, 200)
        self.assertEqual(checkin.get_json()["reservation"]["status"], "CHECKED_IN")

        # Cannot student-cancel a CHECKED_IN reservation -> 400 INVARIANT_VIOLATION
        cancel_checked_in = self.client.post(
            "/api/reservations/cancel",
            headers=s2_headers,
            json={"reservation_id": "RES-102"},
        )
        self.assertEqual(cancel_checked_in.status_code, 400)
        self.assertEqual(cancel_checked_in.get_json()["code"], "INVARIANT_VIOLATION")

        # Complete CHECKED_IN reservation RES-102 -> COMPLETED
        complete = self.client.post(
            "/api/reservations/complete",
            headers=a2_headers,
            json={"reservation_id": "RES-102"},
        )
        self.assertEqual(complete.status_code, 200)
        self.assertEqual(complete.get_json()["reservation"]["status"], "COMPLETED")

        # Cancel RES-104 by owner student 202401004
        cancel = self.client.post(
            "/api/reservations/cancel",
            headers=s4_headers,
            json={"reservation_id": "RES-104"},
        )
        self.assertEqual(cancel.status_code, 200)
        self.assertEqual(cancel.get_json()["reservation"]["status"], "CANCELLED_BY_STUDENT")

        # Missing / unknown reservation
        self.assertEqual(
            self.client.post("/api/reservations/checkin", headers=a2_headers, json={}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/reservations/complete", headers=a2_headers, json={}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/reservations/cancel",
                headers=s4_headers,
                json={"reservation_id": "RES-999"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/reservations/complete",
                headers=a2_headers,
                json={"reservation_id": "RES-999"},
            ).status_code,
            404,
        )

    def test_toggle_machine_status(self) -> None:
        a1_headers = self._auth_headers("A-01")
        a2_headers = self._auth_headers("A-02")

        resp = self.client.post(
            "/api/machines/toggle-status",
            headers=a1_headers,
            json={"machine_id": "M-C1-04", "actor_id": "A-01"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["machine"]["status"], "IN_SERVICE")

        resp2 = self.client.post(
            "/api/machines/toggle-status",
            headers=a1_headers,
            json={"machine_id": "M-C1-04", "actor_id": "A-01"},
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.get_json()["machine"]["status"], "OUT_OF_SERVICE")
        self.assertEqual(resp2.get_json()["cancelled_reservation_ids"], [])

        # Marking a machine with an ACTIVE reservation OUT_OF_SERVICE cancels it by system
        resp3 = self.client.post(
            "/api/machines/toggle-status",
            headers=a2_headers,
            json={"machine_id": "M-C2-02", "actor_id": "A-02"},
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual(resp3.get_json()["machine"]["status"], "OUT_OF_SERVICE")
        self.assertIn("RES-102", resp3.get_json()["cancelled_reservation_ids"])
        state = self.client.get("/api/state").get_json()
        res_102 = next(r for r in state["reservations"] if r["reservation_id"] == "RES-102")
        self.assertEqual(res_102["status"], "CANCELLED_BY_SYSTEM")

        self.assertEqual(
            self.client.post("/api/machines/toggle-status", headers=a1_headers, json={}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/machines/toggle-status",
                headers=a1_headers,
                json={"machine_id": "M-NOPE", "actor_id": "A-01"},
            ).status_code,
            404,
        )

    def test_toggle_machine_status_only_by_the_on_duty_assistant_or_a_coordinator(self) -> None:
        url = "/api/machines/toggle-status"
        a1_headers = self._auth_headers("A-01")
        missing = self.client.post(url, headers=a1_headers, json={})
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.get_json()["code"], "INVALID_REQUEST")

        # At 08:30 A-01 covers LAB-C1 (SH-101) and A-02 covers LAB-C2 (SH-103).
        for actor in ("A-02", "C-C1", "C-SUP", "202401001"):
            with self.subTest(actor=actor):
                denied = self.client.post(
                    url,
                    headers=self._auth_headers(actor),
                    json={"machine_id": "M-C1-02", "actor_id": actor},
                )
                self.assertEqual(denied.status_code, 403)
                self.assertEqual(denied.get_json()["code"], "AUTHORIZATION_ERROR")
        state = self.client.get("/api/state").get_json()
        machine = next(m for m in state["machines"] if m["machine_id"] == "M-C1-02")
        self.assertEqual(machine["status"], "IN_SERVICE")

        oos = self.client.post(
            url, headers=a1_headers, json={"machine_id": "M-C1-02", "actor_id": "A-01"}
        )
        self.assertEqual(oos.status_code, 200)
        self.assertEqual(set(oos.get_json()), {"machine", "cancelled_reservation_ids", "notifications"})
        self.assertEqual(oos.get_json()["machine"]["status"], "OUT_OF_SERVICE")

        # Repaired: the coordinator of another lab may not, the lab's coordinator may.
        other = self.client.post(
            url,
            headers=self._auth_headers("C-C2"),
            json={"machine_id": "M-C1-02", "actor_id": "C-C2"},
        )
        self.assertEqual(other.status_code, 403)
        repaired = self.client.post(
            url,
            headers=self._auth_headers("C-C1"),
            json={"machine_id": "M-C1-02", "actor_id": "C-C1"},
        )
        self.assertEqual(repaired.status_code, 200)
        self.assertEqual(repaired.get_json()["machine"]["status"], "IN_SERVICE")
        self.assertEqual(repaired.get_json()["cancelled_reservation_ids"], [])

        # After SH-101 ends (12:00) A-01 is no longer on duty in LAB-C1.
        self.client.post("/api/clock/advance", json={"iso_datetime": "2026-11-01T12:00"})
        late = self.client.post(
            url, headers=a1_headers, json={"machine_id": "M-C1-02", "actor_id": "A-01"}
        )
        self.assertEqual(late.status_code, 403)

    def test_assign_shift_that_starts_in_the_past_is_rejected(self) -> None:
        # The demo clock is 2026-11-01 08:30; Saturday 2026-10-31 is inside A-02's availability.
        resp = self.client.post(
            "/api/shifts/assign",
            headers=self._auth_headers("C-C2"),
            json={
                "coordinator_id": "C-C2",
                "lab_id": "LAB-C2",
                "assistant_id": "A-02",
                "day_date": "2026-10-31",
                "start_time": "09:00",
                "end_time": "11:00",
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json()["code"], "INVARIANT_VIOLATION")
        self.assertIn("before the current time", resp.get_json()["error"])
        state = self.client.get("/api/state").get_json()
        self.assertFalse(any(s["day_date"] == "2026-10-31" for s in state["shifts"]))

    def test_attendance_mark_input_and_not_found_errors(self) -> None:
        url = "/api/attendance/mark"
        a1_headers = self._auth_headers("A-01")
        cases = (
            ({"assistant_id": "A-01", "action": "checkin"}, 400, "INVALID_REQUEST"),
            ({"assistant_id": "A-01", "shift_id": "SH-101", "action": "nap"}, 400, "INVALID_REQUEST"),
            ({"assistant_id": "A-01", "shift_id": "SH-NOPE", "action": "checkin"}, 404, "NOT_FOUND"),
            ({"assistant_id": "A-01", "action": "checkout"}, 404, "NOT_FOUND"),
        )
        for body, status, code in cases:
            with self.subTest(body=body):
                resp = self.client.post(url, headers=a1_headers, json=body)
                self.assertEqual(resp.status_code, status)
                self.assertEqual(resp.get_json()["code"], code)

    def test_noshow_is_released_automatically_after_grace_period(self) -> None:
        # A-02 checks in to SH-103 (LAB-C2) so the shift IS covered.
        self.assertEqual(
            self.client.post(
                "/api/attendance/mark",
                headers=self._auth_headers("A-02"),
                json={"assistant_id": "A-02", "shift_id": "SH-103", "action": "checkin"},
            ).status_code,
            201,
        )
        # RES-102 starts at 08:20; at 08:35 it is still inside the 15-minute window.
        self.client.post("/api/clock/advance", json={"minutes": 5})
        state = self.client.get("/api/state", headers=self._auth_headers("202401002")).get_json()
        res_102 = next(r for r in state["reservations"] if r["reservation_id"] == "RES-102")
        self.assertEqual(res_102["status"], "ACTIVE")

        self.client.post("/api/clock/advance", json={"minutes": 1})  # 08:36
        state = self.client.get("/api/state", headers=self._auth_headers("202401002")).get_json()
        res_102 = next(r for r in state["reservations"] if r["reservation_id"] == "RES-102")
        self.assertEqual(res_102["status"], "RELEASED_NO_SHOW")
        self.assertTrue(
            any(n["recipient_id"] == "202401002" and "RES-102" in n["body"] for n in state["notifications"])
        )

    def test_out_of_service_cancels_only_pending_reservations_and_notifies(self) -> None:
        s1_headers = self._auth_headers("202401001")
        a1_headers = self._auth_headers("A-01")
        a2_headers = self._auth_headers("A-02")
        a3_headers = self._auth_headers("A-03")

        # A future reservation on M-C1-02 (09:00-11:00).
        created = self.client.post(
            "/api/reservations",
            headers=s1_headers,
            json={
                "student_id": "202401001",
                "lab_id": "LAB-C1",
                "machine_id": "M-C1-02",
                "day_date": "2026-11-01",
                "start_time": "09:00",
                "end_time": "11:00",
            },
        )
        self.assertEqual(created.status_code, 201)
        res_id = created.get_json()["reservation"]["reservation_id"]

        toggle = self.client.post(
            "/api/machines/toggle-status",
            headers=a1_headers,
            json={"machine_id": "M-C1-02", "actor_id": "A-01"},
        )
        self.assertEqual(toggle.status_code, 200)
        body = toggle.get_json()
        self.assertEqual(body["cancelled_reservation_ids"], [res_id])
        self.assertEqual(len(body["notifications"]), 1)
        notice = body["notifications"][0]
        self.assertEqual(notice["recipient_id"], "202401001")
        self.assertIn("fuera de servicio", notice["subject"])
        self.assertIn(res_id, notice["body"])

        # A reservation in use (CHECKED_IN, RES-103 on M-C2-05) is not cancelled.
        in_use = self.client.post(
            "/api/machines/toggle-status",
            headers=a2_headers,
            json={"machine_id": "M-C2-05", "actor_id": "A-02"},
        )
        self.assertEqual(in_use.get_json()["cancelled_reservation_ids"], [])
        self.assertEqual(in_use.get_json()["notifications"], [])

        # A-03 checks in to SH-104 so RES-104 (09:00-11:00, never checked in) ends up
        # released as a no-show at 11:30 rather than cancelled by system.
        self.assertEqual(
            self.client.post(
                "/api/attendance/mark",
                headers=a3_headers,
                json={"assistant_id": "A-03", "shift_id": "SH-104", "action": "checkin"},
            ).status_code,
            201,
        )
        self.client.post("/api/clock/advance", json={"iso_datetime": "2026-11-01T11:30"})
        past = self.client.post(
            "/api/machines/toggle-status",
            headers=a3_headers,
            json={"machine_id": "M-SJ1-01", "actor_id": "A-03"},
        )
        self.assertEqual(past.get_json()["cancelled_reservation_ids"], [])
        state = self.client.get("/api/state").get_json()
        res_104 = next(r for r in state["reservations"] if r["reservation_id"] == "RES-104")
        self.assertEqual(res_104["status"], "RELEASED_NO_SHOW")

    def test_checkout_in_the_same_minute_returns_attendance_too_short(self) -> None:
        a1_headers = self._auth_headers("A-01")
        checkin = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"assistant_id": "A-01", "shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(checkin.status_code, 201)
        too_short = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"assistant_id": "A-01", "action": "checkout"},
        )
        self.assertEqual(too_short.status_code, 409)
        self.assertEqual(too_short.get_json()["code"], "ATTENDANCE_TOO_SHORT")

        self.client.post("/api/clock/advance", json={"minutes": 1})
        ok = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"assistant_id": "A-01", "action": "checkout"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.get_json()["attendance"]["is_closed"])

    def test_payroll_close_and_export(self) -> None:
        c1_headers = self._auth_headers("C-C1")
        sup_headers = self._auth_headers("C-SUP")

        # Non-support coordinator -> 403
        forbidden = self.client.post(
            "/api/payroll/close",
            headers=c1_headers,
            json={"year": 2026, "month": 10, "coordinator_id": "C-C1"},
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden.get_json()["code"], "AUTHORIZATION_ERROR")

        # Close 2026-10
        closed = self.client.post(
            "/api/payroll/close",
            headers=sup_headers,
            json={"year": 2026, "month": 10, "coordinator_id": "C-SUP"},
        )
        self.assertEqual(closed.status_code, 200)
        payload = closed.get_json()
        self.assertEqual(payload["closure"]["period"], "2026-10")
        self.assertEqual(payload["export_artifact"]["filename"], "becas_payroll_2026_10.csv")
        self.assertGreaterEqual(len(payload["notifications"]), 1)

        # Re-close -> 409 MONTH_CLOSURE_ERROR
        reclose = self.client.post(
            "/api/payroll/close",
            headers=sup_headers,
            json={"year": 2026, "month": 10, "coordinator_id": "C-SUP"},
        )
        self.assertEqual(reclose.status_code, 409)
        self.assertEqual(reclose.get_json()["code"], "MONTH_CLOSURE_ERROR")

        # Export CSV (support role allowed, coordinator forbidden)
        self.assertEqual(
            self.client.get("/api/payroll/export?year=2026&month=10", headers=c1_headers).status_code,
            403,
        )
        csv_resp = self.client.get("/api/payroll/export?year=2026&month=10", headers=sup_headers)
        self.assertEqual(csv_resp.status_code, 200)
        self.assertEqual(csv_resp.headers.get("Content-Type"), "text/csv; charset=utf-8")
        self.assertEqual(
            csv_resp.headers.get("Content-Disposition"),
            'attachment; filename="becas_payroll_2026_10.csv"',
        )
        self.assertIn("A-01", csv_resp.get_data(as_text=True))

        # Missing artifact / invalid params
        self.assertEqual(
            self.client.get("/api/payroll/export?year=2026&month=9", headers=sup_headers).status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/api/payroll/export?year=abc&month=10", headers=sup_headers).status_code,
            400,
        )

    def test_attendance_mark_clock_advance_and_reset(self) -> None:
        a1_headers = self._auth_headers("A-01")
        a2_headers = self._auth_headers("A-02")

        # Checkin
        checkin = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"assistant_id": "A-01", "shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(checkin.status_code, 201)
        att = checkin.get_json()["attendance"]
        self.assertFalse(att["is_closed"])

        # Duplicate checkin -> 409 ATTENDANCE_ALREADY_OPEN
        dup = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"assistant_id": "A-01", "shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(dup.status_code, 409)
        self.assertEqual(dup.get_json()["code"], "ATTENDANCE_ALREADY_OPEN")

        # Wrong assistant for shift -> 409 INVARIANT_VIOLATION
        wrong = self.client.post(
            "/api/attendance/mark",
            headers=a2_headers,
            json={"assistant_id": "A-02", "shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(wrong.get_json()["code"], "INVARIANT_VIOLATION")

        # Advance clock by 90 minutes
        adv = self.client.post("/api/clock/advance", json={"minutes": 90})
        self.assertEqual(adv.status_code, 200)
        self.assertEqual(adv.get_json()["clock"], "2026-11-01T10:00:00")

        # Checkout
        checkout = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"assistant_id": "A-01", "action": "checkout"},
        )
        self.assertEqual(checkout.status_code, 200)
        self.assertTrue(checkout.get_json()["attendance"]["is_closed"])
        self.assertEqual(checkout.get_json()["attendance"]["worked_hours"], 1.5)

        # Invalid clock advance
        self.assertEqual(
            self.client.post("/api/clock/advance", json={"minutes": 0}).status_code,
            400,
        )

        # Reset
        reset = self.client.post("/api/reset", json={})
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(reset.get_json()["clock"], "2026-11-01T08:30:00")

    def test_spa_serving_with_and_without_dist_build(self) -> None:
        # Without frontend/dist/index.html -> helpful 200 response
        with tempfile.TemporaryDirectory() as empty_tmp:
            missing_app = create_app(
                frontend_dir=Path(empty_tmp) / "missing_dist",
                db_path=":memory:",
            )
            missing_client = missing_app.test_client()
            with missing_client.get("/") as missing_resp:
                self.assertEqual(missing_resp.status_code, 200)
                self.assertIn("frontend/dist", missing_resp.get_data(as_text=True))

        # With a built frontend/dist directory
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp)
            assets = dist / "assets"
            assets.mkdir()
            (dist / "index.html").write_text("<html><body>SPA_INDEX</body></html>", encoding="utf-8")
            (assets / "main.js").write_text("console.log('compulab');", encoding="utf-8")

            spa_app = create_app(frontend_dir=dist, db_path=":memory:")
            spa_client = spa_app.test_client()

            with spa_client.get("/") as root:
                self.assertEqual(root.status_code, 200)
                self.assertIn("SPA_INDEX", root.get_data(as_text=True))

            with spa_client.get("/assets/main.js") as asset:
                self.assertEqual(asset.status_code, 200)
                self.assertIn("console.log('compulab')", asset.get_data(as_text=True))

            with spa_client.get("/coordinator/shifts") as fallback:
                self.assertEqual(fallback.status_code, 200)
                self.assertIn("SPA_INDEX", fallback.get_data(as_text=True))

            with spa_client.get("/api/nonexistent") as api_404:
                self.assertEqual(api_404.status_code, 404)
                self.assertEqual(api_404.get_json()["code"], "NOT_FOUND")

    def test_auth_login_success_and_invalid_credentials(self) -> None:
        # Student by ID
        res_student = self.client.post(
            "/api/auth/login",
            json={"identifier": "202401001", "password": "compulab123"},
        )
        self.assertEqual(res_student.status_code, 200)
        self.assertEqual(res_student.get_json()["role"], "student")
        self.assertEqual(res_student.get_json()["persona_id"], "202401001")

        # Student by email (case-insensitive)
        res_email = self.client.post(
            "/api/auth/login",
            json={"identifier": "ECALDERON@estudiantec.cr", "password": "compulab123"},
        )
        self.assertEqual(res_email.status_code, 200)
        self.assertEqual(res_email.get_json()["persona_id"], "202401001")

        # Assistant, Coordinator, Support by ID and by email (case-insensitive)
        for ident, expected_role, expected_id in (
            ("A-01", "assistant", "A-01"),
            ("DFERNANDEZ@tec.ac.cr", "assistant", "A-01"),
            ("mcastro@tec.ac.cr", "assistant", "A-02"),
            ("gmora@tec.ac.cr", "assistant", "A-03"),
            ("cnavarro@tec.ac.cr", "assistant", "A-INACTIVE"),
            ("C-C1", "coordinator", "C-C1"),
            ("CMENDEZ@tec.ac.cr", "coordinator", "C-C1"),
            ("ljimenez@tec.ac.cr", "coordinator", "C-C2"),
            ("asolano@tec.ac.cr", "coordinator", "C-SJ1"),
            ("vrojas@tec.ac.cr", "coordinator", "C-SJ2"),
            ("C-SUP", "support", "C-SUP"),
            ("SVARGAS@tec.ac.cr", "support", "C-SUP"),
        ):
            ok = self.client.post(
                "/api/auth/login",
                json={"identifier": ident, "password": "compulab123"},
            )
            self.assertEqual(ok.status_code, 200, f"Failed login for {ident}")
            self.assertEqual(ok.get_json()["role"], expected_role)
            self.assertEqual(ok.get_json()["persona_id"], expected_id)

        # Ensure every seeded user in /api/state has a non-empty email for support role
        state = self.client.get("/api/state", headers=self._auth_headers("C-SUP")).get_json()
        for group in ("students", "assistants", "coordinators"):
            for user in state[group]:
                self.assertTrue(user.get("email"), f"Missing email in {group}: {user}")
        # Login response includes signed token
        self.assertTrue(res_student.get_json().get("token"))

        # Wrong password -> 401
        bad_pw = self.client.post(
            "/api/auth/login",
            json={"identifier": "202401001", "password": "wrong"},
        )
        self.assertEqual(bad_pw.status_code, 401)
        self.assertEqual(bad_pw.get_json()["code"], "AUTHENTICATION_FAILED")

        # Missing fields -> 400
        missing = self.client.post("/api/auth/login", json={"identifier": "202401001"})
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.get_json()["code"], "INVALID_REQUEST")

    def test_sqlite_persistence_across_app_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "persist_test.db"

            app1 = create_app(db_path=db_file)
            with closing(app1.config["COMPULAB_RUNTIME"].store):
                client1 = app1.test_client()

                # Mutate clock and machine status in app1
                adv = client1.post("/api/clock/advance", json={"minutes": 45})
                self.assertEqual(adv.status_code, 200)
                toggle = client1.post(
                    "/api/machines/toggle-status",
                    headers=self._auth_headers("A-01", client1),
                    json={"machine_id": "M-C1-01", "actor_id": "A-01"},
                )
                self.assertEqual(toggle.status_code, 200)

            # Recreate app from the same SQLite file
            app2 = create_app(db_path=db_file)
            with closing(app2.config["COMPULAB_RUNTIME"].store):
                client2 = app2.test_client()
                state = client2.get("/api/state").get_json()
                self.assertEqual(state["clock"], "2026-11-01T09:15:00")
                m = next(x for x in state["machines"] if x["machine_id"] == "M-C1-01")
                self.assertEqual(m["status"], "OUT_OF_SERVICE")

    def test_sqlite_keeps_accepted_outside_availability_and_migrates_old_files(self) -> None:
        import sqlite3
        from datetime import date, time

        from compulab.domain.entities import Shift
        from compulab.domain.value_objects import TimeSlot
        from compulab.infrastructure.persistence import open_sqlite_store

        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "old_schema.db"
            # A file created before the column existed.
            with closing(sqlite3.connect(db_file)) as legacy:
                legacy.execute(
                    "CREATE TABLE shifts (shift_id TEXT PRIMARY KEY, lab_id TEXT NOT NULL, "
                    "assistant_id TEXT NOT NULL, day_date TEXT NOT NULL, start_time TEXT NOT NULL, "
                    "end_time TEXT NOT NULL, status TEXT NOT NULL)"
                )
                legacy.execute(
                    "INSERT INTO shifts VALUES ('SH-OLD', 'LAB-C1', 'A-01', '2026-11-02', '08:00', '12:00', 'SCHEDULED')"
                )
                legacy.commit()

            with closing(open_sqlite_store(db_file)) as store:
                old = store.shift_repo.get_by_id("SH-OLD")
                self.assertIsNotNone(old)
                self.assertFalse(old.accepted_outside_availability)

                store.shift_repo.save(
                    Shift(
                        "SH-NEW",
                        "LAB-C1",
                        "A-01",
                        TimeSlot(date(2026, 11, 3), time(8, 0), time(10, 0)),
                        accepted_outside_availability=True,
                    )
                )

            with closing(open_sqlite_store(db_file)) as reopened:  # migration is idempotent
                self.assertTrue(reopened.shift_repo.get_by_id("SH-NEW").accepted_outside_availability)
                self.assertFalse(reopened.shift_repo.get_by_id("SH-OLD").accepted_outside_availability)

    def test_payroll_export_works_after_restart_from_the_stored_closure(self) -> None:
        # The CSV cache is per process: a new instance (restart or another worker)
        # regenerates it from the persisted closure instead of failing with 500.
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "export_test.db"
            app1 = create_app(db_path=db_file)
            with closing(app1.config["COMPULAB_RUNTIME"].store):
                c1 = app1.test_client()
                closed = c1.post(
                    "/api/payroll/close",
                    headers=self._auth_headers("C-SUP", c1),
                    json={"year": 2026, "month": 10, "coordinator_id": "C-SUP"},
                )
                self.assertEqual(closed.status_code, 200)
                original_csv = closed.get_json()["export_artifact"]["content"]

            app2 = create_app(db_path=db_file)
            with closing(app2.config["COMPULAB_RUNTIME"].store):
                client2 = app2.test_client()
                self.assertEqual(app2.config["COMPULAB_RUNTIME"].container.exported_artifacts, {})
                csv_resp = client2.get(
                    "/api/payroll/export?year=2026&month=10",
                    headers=self._auth_headers("C-SUP", client2),
                )
                self.assertEqual(csv_resp.status_code, 200)
                self.assertEqual(
                    csv_resp.headers.get("Content-Disposition"),
                    'attachment; filename="becas_payroll_2026_10.csv"',
                )
                self.assertEqual(csv_resp.get_data(as_text=True), original_csv)
                self.assertIn("TOTAL", csv_resp.get_data(as_text=True))

    def test_assistant_accepted_override_must_be_a_json_boolean(self) -> None:
        c2_headers = self._auth_headers("C-C2")
        body = {
            "coordinator_id": "C-C2",
            "lab_id": "LAB-C2",
            "assistant_id": "A-02",
            "day_date": "2026-11-03",  # Tuesday: outside A-02's declared availability
            "start_time": "08:00",
            "end_time": "12:00",
        }
        for bad in ("false", "true", 0, 1, None, [], {}):
            with self.subTest(value=bad):
                resp = self.client.post(
                    "/api/shifts/assign",
                    headers=c2_headers,
                    json={**body, "assistant_accepted_override": bad},
                )
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(resp.get_json()["code"], "INVALID_REQUEST")
                self.assertIn("assistant_accepted_override", resp.get_json()["error"])

        # Real false: the domain rule applies (outside availability -> 409).
        rejected = self.client.post(
            "/api/shifts/assign",
            headers=c2_headers,
            json={**body, "assistant_accepted_override": False},
        )
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(rejected.get_json()["code"], "AVAILABILITY_REJECTED")

        ok = self.client.post(
            "/api/shifts/assign",
            headers=c2_headers,
            json={**body, "assistant_accepted_override": True},
        )
        self.assertEqual(ok.status_code, 201)
        shift = ok.get_json()["shift"]
        self.assertTrue(shift["accepted_outside_availability"])
        # Reloaded from the database, the flag is kept.
        state = self.client.get("/api/state").get_json()
        stored = next(s for s in state["shifts"] if s["shift_id"] == shift["shift_id"])
        self.assertTrue(stored["accepted_outside_availability"])

    def test_shift_ending_without_checkin_becomes_uncovered_and_notifies(self) -> None:
        c1_headers = self._auth_headers("C-C1")
        c2_headers = self._auth_headers("C-C2")
        sup_headers = self._auth_headers("C-SUP")
        s1_headers = self._auth_headers("202401001")
        a1_headers = self._auth_headers("A-01")
        a2_headers = self._auth_headers("A-02")

        # A-01 also covers LAB-C1 12:00-14:00, so a reservation can cross SH-101's end.
        extra = self.client.post(
            "/api/shifts/assign",
            headers=c1_headers,
            json={
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-01",
                "start_time": "12:00",
                "end_time": "14:00",
            },
        )
        self.assertEqual(extra.status_code, 201)
        crossing = self.client.post(
            "/api/reservations",
            headers=s1_headers,
            json={
                "student_id": "202401001",
                "lab_id": "LAB-C1",
                "machine_id": "M-C1-02",
                "day_date": "2026-11-01",
                "start_time": "11:50",
                "end_time": "12:50",
            },
        )
        self.assertEqual(crossing.status_code, 201)
        res_id = crossing.get_json()["reservation"]["reservation_id"]
        # SH-103 (LAB-C2, 08:00-12:00) is covered: Mariana Castro checks in.
        checkin = self.client.post(
            "/api/attendance/mark",
            headers=a2_headers,
            json={"assistant_id": "A-02", "shift_id": "SH-103", "action": "checkin"},
        )
        self.assertEqual(checkin.status_code, 201)

        self.client.post("/api/clock/advance", json={"iso_datetime": "2026-11-01T11:59"})
        state_c1 = self.client.get("/api/state", headers=c1_headers).get_json()
        status = {s["shift_id"]: s["status"] for s in state_c1["shifts"]}
        self.assertEqual(status["SH-101"], "SCHEDULED")
        self.assertFalse(any(n["subject"].startswith("Turno no cubierto") for n in state_c1["notifications"]))

        self.client.post("/api/clock/advance", json={"minutes": 1})  # 12:00, SH-101/103/104 end
        state_c1 = self.client.get("/api/state", headers=c1_headers).get_json()
        state_sup = self.client.get("/api/state", headers=sup_headers).get_json()
        state_c2 = self.client.get("/api/state", headers=c2_headers).get_json()
        state_s1 = self.client.get("/api/state", headers=s1_headers).get_json()
        status = {s["shift_id"]: s["status"] for s in state_c1["shifts"]}
        self.assertEqual(status["SH-101"], "UNCOVERED")  # LAB-C1, nobody checked in
        self.assertEqual(status["SH-104"], "UNCOVERED")  # LAB-SJ1, nobody checked in
        self.assertEqual(status["SH-103"], "SCHEDULED")  # had a check-in
        self.assertEqual(status["SH-102"], "SCHEDULED")  # 18:00, not over yet
        self.assertTrue(
            any(
                n["subject"] == "Turno no cubierto: Lab Rojo" and "SH-101" in n["body"]
                for n in state_c1["notifications"]
            )
        )
        self.assertTrue(
            any(
                n["subject"] == "Turno no cubierto: Lab Rojo" and "SH-101" in n["body"]
                for n in state_sup["notifications"]
            )
        )
        self.assertFalse(
            any(n["subject"].startswith("Turno no cubierto") for n in state_c2["notifications"])
        )

        # The crossing reservation lost its 11:50-12:00 coverage: cancelled, student told.
        reservation = next(r for r in state_s1["reservations"] if r["reservation_id"] == res_id)
        self.assertEqual(reservation["status"], "CANCELLED_BY_SYSTEM")
        student_notice = [n for n in state_s1["notifications"] if n["recipient_id"] == "202401001"][-1]
        self.assertEqual(student_notice["subject"], "Reserva cancelada: turno sin asistente")
        self.assertIn(res_id, student_notice["body"])

        # Reading the state again changes nothing more.
        again = self.client.get("/api/state", headers=c1_headers).get_json()
        self.assertEqual(len(again["notifications"]), len(state_c1["notifications"]))

        # An UNCOVERED shift no longer accepts a check-in.
        late = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"assistant_id": "A-01", "shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(late.status_code, 409)
        self.assertEqual(late.get_json()["code"], "INVARIANT_VIOLATION")

    def test_unauthenticated_protected_endpoints_return_401(self) -> None:
        cases = (
            ("post", "/api/shifts/assign", {"lab_id": "LAB-C1"}),
            ("post", "/api/payroll/close", {"year": 2026, "month": 10}),
            ("get", "/api/payroll/export?year=2026&month=10", None),
            ("post", "/api/reservations", {"lab_id": "LAB-C1"}),
            ("post", "/api/reservations/cancel", {"reservation_id": "RES-104"}),
            ("post", "/api/reservations/checkin", {"reservation_id": "RES-102"}),
            ("post", "/api/reservations/complete", {"reservation_id": "RES-103"}),
            ("post", "/api/attendance/mark", {"shift_id": "SH-101", "action": "checkin"}),
            ("post", "/api/attendance/admin-close", {"record_id": "AR-1"}),
            ("post", "/api/machines/toggle-status", {"machine_id": "M-C1-01"}),
        )
        for method, path, body in cases:
            with self.subTest(method=method, path=path):
                resp = (
                    getattr(self.client, method)(path, json=body)
                    if body is not None
                    else getattr(self.client, method)(path)
                )
                self.assertEqual(resp.status_code, 401)
                self.assertEqual(resp.get_json()["code"], "UNAUTHORIZED")

    def test_impersonation_returns_403_authorization_error(self) -> None:
        c2_headers = self._auth_headers("C-C2")
        imp_shift = self.client.post(
            "/api/shifts/assign",
            headers=c2_headers,
            json={
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": "2026-11-02",
                "start_time": "13:00",
                "end_time": "15:00",
            },
        )
        self.assertEqual(imp_shift.status_code, 403)
        self.assertEqual(imp_shift.get_json()["code"], "AUTHORIZATION_ERROR")

        s2_headers = self._auth_headers("202401002")
        imp_res = self.client.post(
            "/api/reservations",
            headers=s2_headers,
            json={
                "student_id": "202401001",
                "lab_id": "LAB-C1",
                "machine_id": "M-C1-02",
                "day_date": "2026-11-01",
                "start_time": "09:00",
                "end_time": "10:00",
            },
        )
        self.assertEqual(imp_res.status_code, 403)
        self.assertEqual(imp_res.get_json()["code"], "AUTHORIZATION_ERROR")

        a2_headers = self._auth_headers("A-02")
        imp_att = self.client.post(
            "/api/attendance/mark",
            headers=a2_headers,
            json={"assistant_id": "A-01", "shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(imp_att.status_code, 403)
        self.assertEqual(imp_att.get_json()["code"], "AUTHORIZATION_ERROR")

    def test_c1_seed_false_and_real_clock_demo_staff_false(self) -> None:
        from datetime import date, timedelta
        from compulab.domain.entities import Laboratory
        from compulab.web.config import Settings

        # (a) seed=False with real clock: NO fake assistants or shifts even if a lab exists
        app_unseeded = create_app(
            settings=Settings(sqlite_path=":memory:", use_real_clock=True, seed=False)
        )
        self.addCleanup(app_unseeded.config["COMPULAB_RUNTIME"].store.close)
        c_unseeded = app_unseeded.config["COMPULAB_RUNTIME"].container
        c_unseeded.lab_repo.save(Laboratory("LAB-C1", "Lab 1", "Cartago", 10))
        self.assertEqual(c_unseeded.assistant_repo.list_all(), [])

        # (b) seed=True, real clock, default demo_staff=False: weekdays are free for CU-04
        app_real = create_app(
            settings=Settings(sqlite_path=":memory:", use_real_clock=True, seed=True)
        )
        self.addCleanup(app_real.config["COMPULAB_RUNTIME"].store.close)
        client_real = app_real.test_client()
        # Pick the next upcoming Monday (weekday 0, when A-01 is available in LAB-C1 08:00-18:00)
        today = date.today()
        days_ahead = (0 - today.weekday()) % 7 or 7
        next_monday = today + timedelta(days=days_ahead)
        assigned = client_real.post(
            "/api/shifts/assign",
            headers=self._auth_headers("C-C1", client_real),
            json={
                "coordinator_id": "C-C1",
                "lab_id": "LAB-C1",
                "assistant_id": "A-01",
                "day_date": next_monday.isoformat(),
                "start_time": "08:00",
                "end_time": "10:00",
            },
        )
        self.assertEqual(assigned.status_code, 201)

    def test_c2_early_and_inactive_assistant_attendance_checkin_rejected(self) -> None:
        # Early attendance check-in: SH-102 starts at 18:00, clock is 08:30 -> 409
        early = self.client.post(
            "/api/attendance/mark",
            headers=self._auth_headers("A-02"),
            json={"assistant_id": "A-02", "shift_id": "SH-102", "action": "checkin"},
        )
        self.assertEqual(early.status_code, 409)

        # Inactive assistant check-in -> 409 INACTIVE_ASSISTANT
        inactive = self.client.post(
            "/api/attendance/mark",
            headers=self._auth_headers("A-INACTIVE"),
            json={"assistant_id": "A-INACTIVE", "shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(inactive.status_code, 409)
        self.assertEqual(inactive.get_json()["code"], "INACTIVE_ASSISTANT")

    def test_c3_reservation_checkin_guards_and_authorization(self) -> None:
        # Early reservation check-in: RES-104 starts at 09:00, clock is 08:30 (>15 min early) -> 409
        early = self.client.post(
            "/api/reservations/checkin",
            headers=self._auth_headers("A-03"),
            json={"reservation_id": "RES-104"},
        )
        self.assertEqual(early.status_code, 409)

        # Student cannot check in their own reservation -> 403 AUTHORIZATION_ERROR
        self_checkin = self.client.post(
            "/api/reservations/checkin",
            headers=self._auth_headers("202401002"),
            json={"reservation_id": "RES-102"},
        )
        self.assertEqual(self_checkin.status_code, 403)
        self.assertEqual(self_checkin.get_json()["code"], "AUTHORIZATION_ERROR")

        # On-duty assistant CAN check in RES-102 -> 200
        ok = self.client.post(
            "/api/reservations/checkin",
            headers=self._auth_headers("A-02"),
            json={"reservation_id": "RES-102"},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_json()["reservation"]["status"], "CHECKED_IN")

    def test_a7_notifications_scoped_and_persist_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "notif_persist.db"
            app1 = create_app(db_path=db_file)
            with closing(app1.config["COMPULAB_RUNTIME"].store):
                c1 = app1.test_client()
                res = c1.post(
                    "/api/reservations",
                    headers=self._auth_headers("202401001", c1),
                    json={
                        "lab_id": "LAB-C1",
                        "machine_id": "M-C1-02",
                        "day_date": "2026-11-01",
                        "start_time": "09:00",
                        "end_time": "10:00",
                    },
                )
                self.assertEqual(res.status_code, 201)

                s1_state = c1.get("/api/state", headers=self._auth_headers("202401001", c1)).get_json()
                s2_state = c1.get("/api/state", headers=self._auth_headers("202401002", c1)).get_json()
                self.assertTrue(
                    all(n["recipient_id"] == "202401001" for n in s1_state["notifications"])
                )
                self.assertGreaterEqual(len(s1_state["notifications"]), 1)
                self.assertFalse(
                    any(n["recipient_id"] == "202401001" for n in s2_state["notifications"])
                )

            # Restart app against the same SQLite DB: notifications survive!
            app2 = create_app(db_path=db_file)
            with closing(app2.config["COMPULAB_RUNTIME"].store):
                c2 = app2.test_client()
                s1_after = c2.get("/api/state", headers=self._auth_headers("202401001", c2)).get_json()
                self.assertTrue(
                    any(n["subject"] == "Reserva confirmada" for n in s1_after["notifications"])
                )

    def test_a8_overdue_reservation_with_uncovered_shift_cancelled_not_noshow(self) -> None:
        # SH-103 (LAB-C2, 08:00-12:00) has NO check-in; advance past RES-102 (08:20) grace to 08:36
        self.client.post("/api/clock/advance", json={"minutes": 6})
        s2_state = self.client.get(
            "/api/state", headers=self._auth_headers("202401002")
        ).get_json()
        res_102 = next(r for r in s2_state["reservations"] if r["reservation_id"] == "RES-102")
        self.assertEqual(res_102["status"], "CANCELLED_BY_SYSTEM")
        self.assertTrue(
            any(
                n["subject"] == "Reserva cancelada: turno sin asistente"
                and "RES-102" in n["body"]
                for n in s2_state["notifications"]
            )
        )

    def test_m9_admin_close_open_attendance_record(self) -> None:
        a1_headers = self._auth_headers("A-01")
        c1_headers = self._auth_headers("C-C1")
        checkin = self.client.post(
            "/api/attendance/mark",
            headers=a1_headers,
            json={"shift_id": "SH-101", "action": "checkin"},
        )
        self.assertEqual(checkin.status_code, 201)
        record_id = checkin.get_json()["attendance"]["record_id"]

        closed = self.client.post(
            "/api/attendance/admin-close",
            headers=c1_headers,
            json={
                "record_id": record_id,
                "check_out_time": "2026-11-01T11:30",
                "reason": "Asistente olvidó marcar salida",
            },
        )
        self.assertEqual(closed.status_code, 200)
        att = closed.get_json()["attendance"]
        self.assertTrue(att["is_closed"])
        self.assertEqual(att["worked_hours"], 3.0)


@unittest.skipUnless(HAS_FLASK, "Flask not installed")
class RealClockCoverageTests(unittest.TestCase):
    """ensure_real_schedules: separate personas, full opening hours, domain rules respected."""

    def test_coverage_schedule_uses_real_personas_and_respects_caps(self) -> None:
        from datetime import date, timedelta
        from decimal import Decimal

        from compulab.domain.value_objects import ShiftStatus
        from compulab.web.seed import (
            COVERAGE_BLOCKS,
            COVERAGE_PERSONAS,
            _free_intervals,
            create_sqlite_container,
            ensure_real_schedules,
        )

        c = create_sqlite_container(":memory:")
        self.addCleanup(c.db.close)
        start = date(2026, 11, 2)  # Monday; seeded shifts already exist on 11-02, 11-04 and 11-07
        days = [start + timedelta(days=i) for i in range(14)]

        def all_shifts() -> list:
            return [
                s for lab in c.lab_repo.list_all() for d in days for s in c.shift_repo.list_by_lab_and_date(lab.lab_id, d)
            ]

        ensure_real_schedules(c, start, days=14)
        generated = all_shifts()

        # Coverage assistants are their own people: no reused student IDs, no notes in names.
        student_ids = {s.student_id for s in c.students}
        for personas in COVERAGE_PERSONAS.values():
            for persona in personas:
                assistant = c.assistant_repo.get_by_id(persona.assistant_id)
                self.assertIsNotNone(assistant)
                self.assertNotIn(persona.student_id, student_ids)
                self.assertNotIn("(", assistant.full_name)
        # Demo logins are untouched.
        for assistant_id in ("A-01", "A-INACTIVE"):
            self.assertIsNotNone(c.assistant_repo.get_by_id(assistant_id))

        # Every lab is staffed during its whole opening hours, closed on Saturdays and Sundays.
        for lab in c.lab_repo.list_all():
            for d in days:
                scheduled = [
                    (s.slot.start_time, s.slot.end_time)
                    for s in c.shift_repo.list_by_lab_and_date(lab.lab_id, d)
                    if s.status == ShiftStatus.SCHEDULED
                ]
                blocks = COVERAGE_BLOCKS.get(d.weekday(), ())
                if blocks:
                    self.assertEqual(_free_intervals(blocks[0][0], blocks[-1][1], scheduled), [], (lab.lab_id, d))
                else:
                    self.assertFalse(
                        any(s.shift_id.startswith(f"SH-{lab.lab_id}-") for s in c.shift_repo.list_by_lab_and_date(lab.lab_id, d))
                    )

        # No assistant exceeds the weekly cap or has overlapping shifts.
        weeks = {d.isocalendar()[:2] for d in days}
        for assistant in c.assistant_repo.list_all():
            for iso_year, iso_week in weeks:
                week = [
                    s
                    for s in c.shift_repo.list_by_assistant_and_week(assistant.assistant_id, iso_year, iso_week)
                    if s.status == ShiftStatus.SCHEDULED
                ]
                hours = sum((s.duration_hours() for s in week), Decimal("0"))
                self.assertLessEqual(hours, assistant.weekly_hours_cap, (assistant.assistant_id, iso_week))
                for i, a in enumerate(week):
                    for b in week[i + 1 :]:
                        self.assertFalse(a.overlaps_with(b.slot), (a.shift_id, b.shift_id))

        # Idempotent.
        ensure_real_schedules(c, start, days=14)
        self.assertEqual(len(all_shifts()), len(generated))

    def test_coverage_schedule_skips_blocks_that_already_ended(self) -> None:
        from datetime import date, datetime, time

        from compulab.domain.value_objects import ShiftStatus
        from compulab.web.seed import create_sqlite_container, ensure_real_schedules

        c = create_sqlite_container(":memory:")
        self.addCleanup(c.db.close)
        monday = date(2026, 11, 9)
        c.clock.set_time(datetime(2026, 11, 9, 12, 0))
        ensure_real_schedules(c, monday, days=1)
        starts = sorted(
            s.slot.start_time for s in c.shift_repo.list_by_lab_and_date("LAB-C1", monday)
        )
        # 07:00-11:00 is over: it is not scheduled after the fact (it would only turn
        # UNCOVERED at once); the running and later blocks are.
        self.assertEqual(starts, [time(11, 0), time(15, 0), time(18, 0)])

        # An UNCOVERED shift keeps its block: it is never overwritten or rescheduled.
        c.clock.set_time(datetime(2026, 11, 9, 15, 0))
        c.mark_uncovered_uc.execute()
        shift = c.shift_repo.get_by_id("SH-LAB-C1-20261109-1100")
        self.assertEqual(shift.status, ShiftStatus.UNCOVERED)
        ensure_real_schedules(c, monday, days=1)
        self.assertEqual(c.shift_repo.get_by_id("SH-LAB-C1-20261109-1100").status, ShiftStatus.UNCOVERED)
        self.assertEqual(len(c.shift_repo.list_by_lab_and_date("LAB-C1", monday)), 3)

    def test_real_clock_seed_settles_past_demo_data_silently(self) -> None:
        from datetime import datetime

        from compulab.domain.value_objects import ReservationStatus, ShiftStatus
        from compulab.infrastructure.persistence import open_sqlite_store
        from compulab.web.seed import _seed_store

        store = open_sqlite_store(":memory:")
        self.addCleanup(store.close)
        # With the real clock the November 2026 demo data may already be history.
        _seed_store(store, None, history_until=datetime(2026, 11, 8, 0, 0))

        self.assertEqual(store.shift_repo.get_by_id("SH-101").status, ShiftStatus.UNCOVERED)
        self.assertEqual(store.shift_repo.get_by_id("SH-111").status, ShiftStatus.UNCOVERED)
        self.assertEqual(store.shift_repo.get_by_id("SH-OCT-01").status, ShiftStatus.COMPLETED)
        self.assertEqual(store.reservation_repo.get_by_id("RES-101").status, ReservationStatus.RELEASED_NO_SHOW)
        self.assertEqual(store.reservation_repo.get_by_id("RES-103").status, ReservationStatus.COMPLETED)

        # The demo clock keeps the live scenario: nothing is settled at seed time.
        demo = open_sqlite_store(":memory:")
        self.addCleanup(demo.close)
        _seed_store(demo, None)
        self.assertEqual(demo.shift_repo.get_by_id("SH-101").status, ShiftStatus.SCHEDULED)
        self.assertEqual(demo.reservation_repo.get_by_id("RES-101").status, ReservationStatus.ACTIVE)
