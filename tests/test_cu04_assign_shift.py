"""Unit tests for CU-04: Assign Shift use case (postconditions & extensions)."""

from datetime import date, datetime, time
from decimal import Decimal
import unittest

from compulab.application.dtos import AssignShiftCommand
from compulab.application.use_cases import AssignShiftUseCase
from compulab.domain.entities import Assistant, Coordinator, Laboratory
from compulab.domain.exceptions import (
    AuthorizationError,
    AvailabilityRejectedError,
    InactiveAssistantError,
    InvariantViolationError,
    OverlapError,
    WeeklyCapExceededError,
)
from compulab.domain.value_objects import (
    AssistantCategory,
    AssistantStatus,
    AvailabilityBlock,
    CoordinatorRole,
    ShiftStatus,
    TimeSlot,
)
from compulab.infrastructure.fake_clock import FakeClock
from compulab.infrastructure.in_memory_repos import (
    InMemoryAssistantRepository,
    InMemoryCoordinatorRepository,
    InMemoryLaboratoryRepository,
    InMemoryShiftRepository,
)
from compulab.infrastructure.notifications import SpyNotificationAdapter


class AssignShiftUseCaseTests(unittest.TestCase):
    """Tests covering all CU-04 postconditions (POS-1..3) and extensions (EXT-1..7)."""

    def setUp(self) -> None:
        self.coord_repo = InMemoryCoordinatorRepository()
        self.lab_repo = InMemoryLaboratoryRepository()
        self.assistant_repo = InMemoryAssistantRepository()
        self.shift_repo = InMemoryShiftRepository()
        self.notifier = SpyNotificationAdapter()

        self.lab_cartago = Laboratory("LAB-C1", "Lab Computo Cartago", "Cartago", 20)
        self.lab_san_jose = Laboratory("LAB-SJ1", "Lab Computo San Jose", "San Jose", 18)
        self.lab_repo.save(self.lab_cartago)
        self.lab_repo.save(self.lab_san_jose)

        self.coord_c1 = Coordinator(
            "COORD-C1", "Jorge Diaz", CoordinatorRole.LAB_COORDINATOR, "LAB-C1"
        )
        self.support_coord = Coordinator(
            "COORD-SUP", "Sofia Salas", CoordinatorRole.SUPPORT_COORDINATOR, None
        )
        self.coord_repo.save(self.coord_c1)
        self.coord_repo.save(self.support_coord)

        # 2026-10-05 is Monday (weekday=0), 2026-10-06 is Tuesday (weekday=1)
        self.monday = date(2026, 10, 5)
        self.tuesday = date(2026, 10, 6)

        self.assistant_elena = Assistant(
            assistant_id="AST-1",
            student_id="20230001",
            full_name="Elena Mora",
            category=AssistantCategory.CATEGORY_A,
            weekly_hours_cap=Decimal("10"),
            status=AssistantStatus.ACTIVE,
            availability=(
                AvailabilityBlock("LAB-C1", 0, time(8, 0), time(16, 0)),
                AvailabilityBlock("LAB-C1", 1, time(8, 0), time(16, 0)),
                AvailabilityBlock("LAB-SJ1", 0, time(8, 0), time(16, 0)),
            ),
        )
        self.assistant_repo.save(self.assistant_elena)

        # "Now" is the Thursday before the week under test, so every slot is upcoming.
        self.clock = FakeClock(datetime(2026, 10, 1, 9, 0))
        self.use_case = AssignShiftUseCase(
            coordinator_repo=self.coord_repo,
            lab_repo=self.lab_repo,
            assistant_repo=self.assistant_repo,
            shift_repo=self.shift_repo,
            clock_port=self.clock,
            notification_port=self.notifier,
        )

    def test_cu04_pos1_creates_and_persists_scheduled_shift_with_single_assistant(self) -> None:
        result = self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-01",
                coordinator_id="COORD-C1",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(8, 0),
                end_time=time(12, 0),
            )
        )

        shift = result.shift
        self.assertEqual(shift.shift_id, "SH-01")
        self.assertEqual(shift.lab_id, "LAB-C1")
        self.assertEqual(shift.assistant_id, "AST-1")
        self.assertEqual(shift.status, ShiftStatus.SCHEDULED)
        self.assertFalse(shift.accepted_outside_availability)

        persisted = self.shift_repo.get_by_id("SH-01")
        self.assertIsNotNone(persisted)
        self.assertEqual(persisted.assistant_id, "AST-1")
        self.assertEqual(len(self.notifier.for_recipient("AST-1")), 1)
        notice = self.notifier.for_recipient("AST-1")[0]
        self.assertEqual(notice.subject, "Nuevo turno asignado")
        self.assertIn("Se le asignó el turno SH-01", notice.body)

    def test_cu04_pos2_increments_weekly_hours_within_becas_cap(self) -> None:
        # First shift: 6 hours (Monday 08:00-14:00)
        self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-01",
                coordinator_id="COORD-C1",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(8, 0),
                end_time=time(14, 0),
            )
        )
        # Second shift in same ISO week: 4 hours (Tuesday 08:00-12:00) -> 6 + 4 == 10h cap
        self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-02",
                coordinator_id="COORD-C1",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.tuesday,
                start_time=time(8, 0),
                end_time=time(12, 0),
            )
        )

        iso_year, iso_week = TimeSlot(self.monday, time(8, 0), time(12, 0)).iso_week()
        week_shifts = self.shift_repo.list_by_assistant_and_week("AST-1", iso_year, iso_week)
        total_hours = sum((s.duration_hours() for s in week_shifts), Decimal("0"))
        self.assertEqual(len(week_shifts), 2)
        self.assertEqual(total_hours, Decimal("10"))

    def test_cu04_pos3_allows_outside_availability_when_assistant_accepts_override(self) -> None:
        # Wednesday is not in AST-1's availability blocks
        wednesday = date(2026, 10, 7)
        result = self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-OVR",
                coordinator_id="COORD-C1",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=wednesday,
                start_time=time(14, 0),
                end_time=time(18, 0),
                assistant_accepted_override=True,
            )
        )

        self.assertEqual(result.shift.status, ShiftStatus.SCHEDULED)
        self.assertTrue(result.shift.accepted_outside_availability)
        self.assertIsNotNone(self.shift_repo.get_by_id("SH-OVR"))

    def test_cu04_support_coordinator_can_assign_shifts_across_both_campuses(self) -> None:
        res_cartago = self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-SUP-C1",
                coordinator_id="COORD-SUP",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(8, 0),
                end_time=time(11, 0),
            )
        )
        res_sj = self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-SUP-SJ1",
                coordinator_id="COORD-SUP",
                lab_id="LAB-SJ1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(12, 0),
                end_time=time(15, 0),
            )
        )

        self.assertEqual(res_cartago.shift.lab_id, "LAB-C1")
        self.assertEqual(res_sj.shift.lab_id, "LAB-SJ1")

    def test_cu04_ext1_rejects_lab_coordinator_managing_another_lab(self) -> None:
        with self.assertRaises(AuthorizationError):
            self.use_case.execute(
                AssignShiftCommand(
                    shift_id="SH-UNAUTH",
                    coordinator_id="COORD-C1",
                    lab_id="LAB-SJ1",
                    assistant_id="AST-1",
                    day_date=self.monday,
                    start_time=time(8, 0),
                    end_time=time(12, 0),
                )
            )
        self.assertIsNone(self.shift_repo.get_by_id("SH-UNAUTH"))

    def test_cu04_ext2_rejects_inactive_resigned_or_dismissed_assistant(self) -> None:
        resigned = Assistant(
            "AST-RES",
            "20230002",
            "Carlos Ruiz",
            AssistantCategory.CATEGORY_B,
            Decimal("10"),
            status=AssistantStatus.RESIGNED,
            availability=(AvailabilityBlock("LAB-C1", 0, time(8, 0), time(16, 0)),),
        )
        dismissed = Assistant(
            "AST-DIS",
            "20230003",
            "Ana Vega",
            AssistantCategory.CATEGORY_B,
            Decimal("10"),
            status=AssistantStatus.DISMISSED,
            availability=(AvailabilityBlock("LAB-C1", 0, time(8, 0), time(16, 0)),),
        )
        self.assistant_repo.save(resigned)
        self.assistant_repo.save(dismissed)

        for ast_id in ("AST-RES", "AST-DIS"):
            with self.subTest(assistant_id=ast_id):
                with self.assertRaises(InactiveAssistantError):
                    self.use_case.execute(
                        AssignShiftCommand(
                            shift_id=f"SH-{ast_id}",
                            coordinator_id="COORD-C1",
                            lab_id="LAB-C1",
                            assistant_id=ast_id,
                            day_date=self.monday,
                            start_time=time(8, 0),
                            end_time=time(10, 0),
                        )
                    )
                self.assertIsNone(self.shift_repo.get_by_id(f"SH-{ast_id}"))

    def test_cu04_ext3_rejects_assistant_overlap_across_different_labs_and_campuses(self) -> None:
        # Assistant already scheduled in Cartago (LAB-C1) 09:00-13:00
        self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-CARTAGO",
                coordinator_id="COORD-SUP",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(9, 0),
                end_time=time(13, 0),
            )
        )

        # Attempting overlapping shift in San Jose (LAB-SJ1) 11:00-15:00 must fail
        with self.assertRaises(OverlapError):
            self.use_case.execute(
                AssignShiftCommand(
                    shift_id="SH-SANJOSE",
                    coordinator_id="COORD-SUP",
                    lab_id="LAB-SJ1",
                    assistant_id="AST-1",
                    day_date=self.monday,
                    start_time=time(11, 0),
                    end_time=time(15, 0),
                )
            )
        self.assertIsNone(self.shift_repo.get_by_id("SH-SANJOSE"))

    def test_cu04_ext4_rejects_shift_exceeding_weekly_becas_cap(self) -> None:
        # 8h already assigned on Monday
        self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-01",
                coordinator_id="COORD-C1",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(8, 0),
                end_time=time(16, 0),
            )
        )

        # Adding 3h on Tuesday (8 + 3 = 11h > 10h cap) must fail
        with self.assertRaises(WeeklyCapExceededError):
            self.use_case.execute(
                AssignShiftCommand(
                    shift_id="SH-OVER-CAP",
                    coordinator_id="COORD-C1",
                    lab_id="LAB-C1",
                    assistant_id="AST-1",
                    day_date=self.tuesday,
                    start_time=time(8, 0),
                    end_time=time(11, 0),
                )
            )
        self.assertIsNone(self.shift_repo.get_by_id("SH-OVER-CAP"))

    def test_cu04_ext5_rejects_undeclared_availability_without_assistant_override(self) -> None:
        wednesday = date(2026, 10, 7)
        with self.assertRaises(AvailabilityRejectedError):
            self.use_case.execute(
                AssignShiftCommand(
                    shift_id="SH-NO-AVAIL",
                    coordinator_id="COORD-C1",
                    lab_id="LAB-C1",
                    assistant_id="AST-1",
                    day_date=wednesday,
                    start_time=time(8, 0),
                    end_time=time(12, 0),
                    assistant_accepted_override=False,
                )
            )
        self.assertIsNone(self.shift_repo.get_by_id("SH-NO-AVAIL"))

    def test_cu04_ext6_rejects_overlapping_shift_already_scheduled_in_same_lab(self) -> None:
        # Existing shift by AST-1 in LAB-C1: 08:00-12:00
        self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-FIRST",
                coordinator_id="COORD-C1",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(8, 0),
                end_time=time(12, 0),
            )
        )

        second_assistant = Assistant(
            assistant_id="AST-2",
            student_id="20230004",
            full_name="Luis Rojas",
            category=AssistantCategory.CATEGORY_A,
            weekly_hours_cap=Decimal("12"),
            availability=(AvailabilityBlock("LAB-C1", 0, time(8, 0), time(16, 0)),),
        )
        self.assistant_repo.save(second_assistant)

        # Assigning a different assistant in the same lab overlapping 10:00-14:00 must fail
        with self.assertRaises(OverlapError):
            self.use_case.execute(
                AssignShiftCommand(
                    shift_id="SH-LAB-OVERLAP",
                    coordinator_id="COORD-C1",
                    lab_id="LAB-C1",
                    assistant_id="AST-2",
                    day_date=self.monday,
                    start_time=time(10, 0),
                    end_time=time(14, 0),
                )
            )
        self.assertIsNone(self.shift_repo.get_by_id("SH-LAB-OVERLAP"))

    def test_cu04_ext7_rejects_shift_in_the_past(self) -> None:
        self.clock.set_time(datetime(2026, 10, 5, 8, 1))
        with self.assertRaises(InvariantViolationError):
            self.use_case.execute(
                AssignShiftCommand(
                    shift_id="SH-PAST",
                    coordinator_id="COORD-C1",
                    lab_id="LAB-C1",
                    assistant_id="AST-1",
                    day_date=self.monday,
                    start_time=time(8, 0),
                    end_time=time(12, 0),
                )
            )
        self.assertIsNone(self.shift_repo.get_by_id("SH-PAST"))
        self.assertEqual(self.notifier.for_recipient("AST-1"), [])

        # A slot starting exactly now is still assignable.
        self.clock.set_time(datetime(2026, 10, 5, 12, 0))
        result = self.use_case.execute(
            AssignShiftCommand(
                shift_id="SH-NOW",
                coordinator_id="COORD-C1",
                lab_id="LAB-C1",
                assistant_id="AST-1",
                day_date=self.monday,
                start_time=time(12, 0),
                end_time=time(14, 0),
            )
        )
        self.assertEqual(result.shift.status, ShiftStatus.SCHEDULED)
