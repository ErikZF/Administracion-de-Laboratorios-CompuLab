"""Unit tests for CU-12: Close Month use case (postconditions & extensions)."""

import csv
from datetime import date, datetime, time
from decimal import Decimal
import io
import unittest

from compulab.application.dtos import CloseMonthCommand
from compulab.application.use_cases import CloseMonthUseCase
from compulab.domain.entities import Assistant, AttendanceRecord, Coordinator, Shift
from compulab.domain.exceptions import AuthorizationError, MonthClosureError
from compulab.domain.value_objects import (
    AssistantCategory,
    CoordinatorRole,
    Money,
    ShiftStatus,
    TariffPolicy,
    TimeSlot,
)
from compulab.infrastructure.exporters import CsvBecasFileExporter
from compulab.infrastructure.fake_clock import FakeClock
from compulab.infrastructure.in_memory_repos import (
    InMemoryAssistantRepository,
    InMemoryAttendanceRepository,
    InMemoryCoordinatorRepository,
    InMemoryMonthlyClosureRepository,
    InMemoryShiftRepository,
    InMemoryTariffPolicyRepository,
)
from compulab.infrastructure.notifications import SpyNotificationAdapter


class CloseMonthUseCaseTests(unittest.TestCase):
    """Tests covering all CU-12 postconditions (POS-1..4) and extensions (EXT-1..6)."""

    def setUp(self) -> None:
        self.coord_repo = InMemoryCoordinatorRepository()
        self.assistant_repo = InMemoryAssistantRepository()
        self.attendance_repo = InMemoryAttendanceRepository()
        self.shift_repo = InMemoryShiftRepository()
        self.policy_repo = InMemoryTariffPolicyRepository()
        self.closure_repo = InMemoryMonthlyClosureRepository()
        self.exporter = CsvBecasFileExporter()
        self.notifier = SpyNotificationAdapter()
        self.clock = FakeClock(datetime(2026, 11, 1, 9, 0))

        self.support_coord = Coordinator("COORD-SUP", "Sofia Salas", CoordinatorRole.SUPPORT_COORDINATOR, None)
        self.coord_repo.save(self.support_coord)

        self.assistant_a = Assistant("AST-A", "20230010", "Elena Mora", AssistantCategory.CATEGORY_A, Decimal("10"))
        self.assistant_b = Assistant("AST-B", "20230011", "Carlos Ruiz", AssistantCategory.CATEGORY_B, Decimal("10"))
        self.assistant_repo.save(self.assistant_a)
        self.assistant_repo.save(self.assistant_b)

        self.policy_2026 = TariffPolicy(
            policy_id="TP-2026",
            effective_from=date(2026, 1, 1),
            rate_cat_a=Money("2000", "CRC"),
            rate_cat_b=Money("2500", "CRC"),
            surcharge_percent=Decimal("25"),
        )
        self.policy_repo.save(self.policy_2026)

        self.use_case = CloseMonthUseCase(
            coordinator_repo=self.coord_repo,
            assistant_repo=self.assistant_repo,
            attendance_repo=self.attendance_repo,
            tariff_policy_repo=self.policy_repo,
            closure_repo=self.closure_repo,
            exporter_port=self.exporter,
            notification_port=self.notifier,
            clock_port=self.clock,
            shift_repo=self.shift_repo,
        )

    def _attend(
        self,
        record_id: str,
        shift_id: str,
        assistant_id: str,
        check_in: datetime,
        check_out: datetime | None,
        shift_start: time | None = None,
        shift_end: time | None = None,
    ) -> None:
        """Save an attendance record and its scheduled shift (defaults to the actual times)."""
        start = shift_start or check_in.time()
        end = shift_end or (check_out.time() if check_out else time(23, 0))
        self.shift_repo.save(
            Shift(
                shift_id,
                "LAB-1",
                assistant_id,
                TimeSlot(check_in.date(), start, end),
                ShiftStatus.COMPLETED if check_out else ShiftStatus.SCHEDULED,
            )
        )
        self.attendance_repo.save(AttendanceRecord(record_id, shift_id, assistant_id, "LAB-1", check_in, check_out))

    def test_cu12_pos1_closes_month_using_actual_attendance_not_scheduled_hours(self) -> None:
        # Scheduled shift was 6h (08:00-14:00), but actual attendance was only 3h (08:00-11:00)
        self.shift_repo.save(
            Shift(
                "SH-1",
                "LAB-1",
                "AST-A",
                TimeSlot(date(2026, 10, 5), time(8, 0), time(14, 0)),
                ShiftStatus.COMPLETED,
            )
        )
        self.attendance_repo.save(
            AttendanceRecord(
                "AR-1",
                "SH-1",
                "AST-A",
                "LAB-1",
                datetime(2026, 10, 5, 8, 0),
                datetime(2026, 10, 5, 11, 0),
            )
        )

        result = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))

        self.assertEqual(len(result.closure.lines), 1)
        line = result.closure.lines[0]
        # Paid for 3 actual hours at 2000 CRC = 6000 CRC (not 6 scheduled hours = 12000 CRC)
        self.assertEqual(line.regular_hours, Decimal("3"))
        self.assertEqual(line.total_pay, Money("6000.00", "CRC"))
        self.assertEqual(result.closure.total_payout, Money("6000.00", "CRC"))
        self.assertIsNotNone(self.closure_repo.get_by_month(2026, 10))

    def test_cu12_pos2_applies_configurable_surcharge_for_1800_and_weekend_shifts(self) -> None:
        # Weekday shift starting at 18:00 (2h) -> surcharge (+25% on 2000 = 2500/h -> 5000)
        self._attend("AR-NIGHT", "SH-NIGHT", "AST-A", datetime(2026, 10, 5, 18, 0), datetime(2026, 10, 5, 20, 0))
        # Saturday shift starting at 09:00 (3h) -> weekend surcharge (+25% on 2000 = 2500/h -> 7500)
        self._attend("AR-WKND", "SH-WKND", "AST-A", datetime(2026, 10, 10, 9, 0), datetime(2026, 10, 10, 12, 0))
        # Weekday daytime shift (2h) -> regular (2000/h -> 4000)
        self._attend("AR-DAY", "SH-DAY", "AST-A", datetime(2026, 10, 6, 9, 0), datetime(2026, 10, 6, 11, 0))

        result = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        line = result.closure.lines[0]
        self.assertEqual(line.regular_hours, Decimal("2"))
        self.assertEqual(line.surcharge_hours, Decimal("5"))
        self.assertEqual(line.base_rate, Money("2000.00", "CRC"))
        self.assertEqual(line.surcharge_rate, Money("2500.00", "CRC"))
        self.assertEqual(line.total_pay, Money("16500.00", "CRC"))

    def test_cu12_pos2b_surcharge_follows_shift_start_not_check_in(self) -> None:
        # 18:00 shift, assistant checks in early at 17:45 -> all 3.25 worked hours with surcharge
        self._attend(
            "AR-EARLY",
            "SH-EVE",
            "AST-A",
            datetime(2026, 10, 5, 17, 45),
            datetime(2026, 10, 5, 21, 0),
            shift_start=time(18, 0),
            shift_end=time(21, 0),
        )
        # 17:00 shift, assistant checks in late at 18:15 -> 0.75 worked hours at base rate
        self._attend(
            "AR-LATE",
            "SH-AFT",
            "AST-A",
            datetime(2026, 10, 6, 18, 15),
            datetime(2026, 10, 6, 19, 0),
            shift_start=time(17, 0),
            shift_end=time(19, 0),
        )

        line = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP")).closure.lines[0]

        self.assertEqual(line.surcharge_hours, Decimal("3.25"))
        self.assertEqual(line.regular_hours, Decimal("0.75"))
        # 3.25h * 2500 + 0.75h * 2000 = 8125 + 1500
        self.assertEqual(line.total_pay, Money("9625.00", "CRC"))

    def test_cu12_pos3_excludes_weekly_excess_hours_from_pay_and_notifies_support_coord(self) -> None:
        # AST-B has 10h weekly cap; worked 12h in same ISO week (8h Mon + 4h Tue)
        self._attend("AR-1", "SH-1", "AST-B", datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 16, 0))
        self._attend("AR-2", "SH-2", "AST-B", datetime(2026, 10, 6, 8, 0), datetime(2026, 10, 6, 12, 0))

        result = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        line = result.closure.lines[0]
        self.assertEqual(line.regular_hours, Decimal("10"))
        self.assertEqual(line.unpaid_excess_hours, Decimal("2"))
        # 10h * 2500 CRC = 25000 CRC (2h excess excluded from pay)
        self.assertEqual(line.total_pay, Money("25000.00", "CRC"))
        self.assertEqual(result.closure.total_excess_hours, Decimal("2"))

        sup_msgs = self.notifier.for_recipient("COORD-SUP")
        self.assertEqual(len(sup_msgs), 2)
        self.assertTrue(any(m.subject == "Horas sobre el tope sin pagar (2026-10)" for m in sup_msgs))
        self.assertTrue(any("Carlos Ruiz (AST-B): 2 h" in m.body for m in sup_msgs))
        self.assertTrue(any(m.subject == "Mes cerrado (2026-10)" for m in sup_msgs))
        self.assertTrue(any("con 1 asistente(s)" in m.body for m in sup_msgs))

    def test_cu12_pos3b_weekly_cap_spans_month_boundary(self) -> None:
        # ISO week 49 runs Mon 2026-11-30 .. Sun 2026-12-06; AST-B cap is 10h.
        self.clock.set_time(datetime(2027, 1, 1, 9, 0))
        self._attend("AR-NOV30", "SH-NOV30", "AST-B", datetime(2026, 11, 30, 8, 0), datetime(2026, 11, 30, 14, 0))
        self._attend("AR-DEC01", "SH-DEC01", "AST-B", datetime(2026, 12, 1, 8, 0), datetime(2026, 12, 1, 14, 0))
        self._attend("AR-DEC03", "SH-DEC03", "AST-B", datetime(2026, 12, 3, 8, 0), datetime(2026, 12, 3, 10, 0))
        # Next ISO week starts with a fresh cap
        self._attend("AR-DEC07", "SH-DEC07", "AST-B", datetime(2026, 12, 7, 8, 0), datetime(2026, 12, 7, 12, 0))

        # November pays its own 6h; December records of the same week are not its business
        nov_line = self.use_case.execute(CloseMonthCommand(2026, 11, "COORD-SUP")).closure.lines[0]
        self.assertEqual(nov_line.regular_hours, Decimal("6"))
        self.assertEqual(nov_line.unpaid_excess_hours, Decimal("0"))

        # December: only 4h of week 49 remain after Nov 30 -> 4h paid, 4h excess; plus 4h in week 50
        self.notifier.clear()
        dec = self.use_case.execute(CloseMonthCommand(2026, 12, "COORD-SUP")).closure
        dec_line = dec.lines[0]
        self.assertEqual(dec_line.regular_hours, Decimal("8"))
        self.assertEqual(dec_line.unpaid_excess_hours, Decimal("4"))
        self.assertEqual(dec_line.total_pay, Money("20000.00", "CRC"))
        self.assertEqual(dec.total_excess_hours, Decimal("4"))
        self.assertTrue(any("(AST-B): 4 h" in m.body for m in self.notifier.for_recipient("COORD-SUP")))

    def test_cu12_pos3c_weekly_cap_spans_year_boundary_when_closing_january(self) -> None:
        # ISO week 2026-W53 runs Mon 2026-12-28 .. Sun 2027-01-03
        self.clock.set_time(datetime(2027, 2, 1, 9, 0))
        self._attend("AR-DEC28", "SH-DEC28", "AST-B", datetime(2026, 12, 28, 8, 0), datetime(2026, 12, 28, 16, 0))
        self._attend("AR-JAN01", "SH-JAN01", "AST-B", datetime(2027, 1, 1, 8, 0), datetime(2027, 1, 1, 12, 0))

        line = self.use_case.execute(CloseMonthCommand(2027, 1, "COORD-SUP")).closure.lines[0]

        self.assertEqual(line.regular_hours, Decimal("2"))
        self.assertEqual(line.unpaid_excess_hours, Decimal("2"))
        self.assertEqual(line.total_pay, Money("5000.00", "CRC"))

    def test_cu12_pos4_exports_becas_csv_artifact_with_consolidated_totals(self) -> None:
        self._attend("AR-A", "SH-A", "AST-A", datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 12, 0))
        self._attend("AR-B", "SH-B", "AST-B", datetime(2026, 10, 5, 18, 0), datetime(2026, 10, 5, 20, 0))

        result = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        artifact = result.export_artifact

        self.assertEqual(artifact.filename, "becas_payroll_2026_10.csv")
        self.assertEqual(artifact.content_type, "text/csv")
        self.assertEqual(artifact.reference, result.closure.export_reference)

        rows = list(csv.reader(io.StringIO(artifact.content)))
        self.assertEqual(
            rows[0],
            [
                "assistant_id",
                "assistant_name",
                "category",
                "regular_hours",
                "surcharge_hours",
                "unpaid_excess_hours",
                "base_rate",
                "surcharge_rate",
                "total_pay",
                "currency",
                "period",
                "student_id",
            ],
        )
        # AST-A: 4h * 2000 = 8000.00; AST-B: 2h * 3125.00 = 6250.00; Total = 14250.00
        self.assertEqual(rows[1][0], "AST-A")
        self.assertEqual(rows[1][8], "8000.00")
        self.assertEqual(rows[1][10], "2026-10")
        self.assertEqual(rows[1][11], "20230010")
        self.assertEqual(rows[2][0], "AST-B")
        self.assertEqual(rows[2][8], "6250.00")
        self.assertEqual(rows[2][10], "2026-10")
        self.assertEqual(rows[2][11], "20230011")
        self.assertEqual(rows[3][0], "# TOTAL")
        self.assertEqual(rows[3][8], "14250.00")
        self.assertEqual(rows[3][9], "CRC")
        self.assertEqual(rows[3][10], "2026-10")

    def test_becas_csv_neutralizes_formula_injection(self) -> None:
        evil = Assistant("AST-EVIL", "=20230099", "+CMD|'/C calc'!A0", AssistantCategory.CATEGORY_A, Decimal("10"))
        self.assistant_repo.save(evil)
        self._attend("AR-E", "SH-E", "AST-EVIL", datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 10, 0))

        result = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        rows = list(csv.reader(io.StringIO(result.export_artifact.content)))
        self.assertEqual(rows[1][1], "'+CMD|'/C calc'!A0")
        self.assertEqual(rows[1][11], "'=20230099")

    def test_becas_csv_hours_have_two_decimals_and_no_exponent(self) -> None:
        # 08:00-12:20 is 4.333... h; paid minus worked leaves Decimal('0E-27') of excess.
        self._attend("AR-A", "SH-A", "AST-A", datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 12, 20))

        result = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))

        row = list(csv.reader(io.StringIO(result.export_artifact.content)))[1]
        self.assertEqual(row[3:6], ["4.33", "0", "0"])
        self.assertTrue(all("E" not in n.body for n in self.notifier.sent))

    def test_cu12_ext1_rejects_reclosing_already_closed_month(self) -> None:
        self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))

        with self.assertRaises(MonthClosureError):
            self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))

    def test_cu12_ext2_rejects_closing_before_first_day_of_next_month(self) -> None:
        self.clock.set_time(datetime(2026, 10, 31, 23, 59))
        with self.assertRaises(MonthClosureError):
            self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        self.assertIsNone(self.closure_repo.get_by_month(2026, 10))

    def test_cu12_ext3_rejects_closing_when_no_tariff_policy_exists(self) -> None:
        empty_policy_repo = InMemoryTariffPolicyRepository()
        uc_no_policy = CloseMonthUseCase(
            coordinator_repo=self.coord_repo,
            assistant_repo=self.assistant_repo,
            attendance_repo=self.attendance_repo,
            tariff_policy_repo=empty_policy_repo,
            closure_repo=self.closure_repo,
            exporter_port=self.exporter,
            notification_port=self.notifier,
            clock_port=self.clock,
        )

        with self.assertRaises(MonthClosureError):
            uc_no_policy.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        self.assertIsNone(self.closure_repo.get_by_month(2026, 10))

    def test_cu12_ext4_rejects_closing_when_open_attendance_record_exists(self) -> None:
        self._attend(
            "AR-OPEN",
            "SH-OPEN",
            "AST-A",
            datetime(2026, 10, 15, 14, 0),
            None,
            shift_start=time(14, 0),
            shift_end=time(18, 0),
        )

        with self.assertRaises(MonthClosureError):
            self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        self.assertIsNone(self.closure_repo.get_by_month(2026, 10))

    def test_cu12_ext4_rejects_closing_when_open_attendance_in_previous_month_straddling_week(self) -> None:
        # ISO week 49 runs Mon 2026-11-30 .. Sun 2026-12-06; open record on Nov 30 blocks closing Dec.
        self.clock.set_time(datetime(2027, 1, 1, 9, 0))
        self._attend(
            "AR-OPEN-NOV30",
            "SH-OPEN-NOV30",
            "AST-B",
            datetime(2026, 11, 30, 8, 0),
            None,
            shift_start=time(8, 0),
            shift_end=time(12, 0),
        )
        self._attend("AR-DEC01", "SH-DEC01", "AST-B", datetime(2026, 12, 1, 8, 0), datetime(2026, 12, 1, 12, 0))

        with self.assertRaises(MonthClosureError):
            self.use_case.execute(CloseMonthCommand(2026, 12, "COORD-SUP"))
        self.assertIsNone(self.closure_repo.get_by_month(2026, 12))

    def test_cu12_ext5_rejects_closing_when_attendance_shift_is_missing(self) -> None:
        self.attendance_repo.save(
            AttendanceRecord(
                "AR-GHOST",
                "SH-GHOST",
                "AST-A",
                "LAB-1",
                datetime(2026, 10, 5, 8, 0),
                datetime(2026, 10, 5, 12, 0),
            )
        )

        with self.assertRaises(MonthClosureError) as ctx:
            self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        self.assertIn("SH-GHOST", str(ctx.exception))
        self.assertIsNone(self.closure_repo.get_by_month(2026, 10))
        self.assertEqual(self.notifier.for_recipient("COORD-SUP"), [])

    def test_cu12_ext6_rejects_closing_by_non_support_coordinator(self) -> None:
        # Precondition: only the support coordinator closes the month; a lab
        # coordinator (even with closable attendance) is rejected before anything changes.
        self.coord_repo.save(Coordinator("COORD-LAB1", "Laura Rojas", CoordinatorRole.LAB_COORDINATOR, "LAB-1"))
        self._attend("AR-1", "SH-1", "AST-A", datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 12, 0))

        with self.assertRaises(AuthorizationError):
            self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-LAB1"))
        self.assertIsNone(self.closure_repo.get_by_month(2026, 10))
        self.assertEqual(self.notifier.sent, [])

        # The support coordinator can still close it afterwards.
        result = self.use_case.execute(CloseMonthCommand(2026, 10, "COORD-SUP"))
        self.assertEqual(result.closure.closed_by, "COORD-SUP")


if __name__ == "__main__":
    unittest.main()
