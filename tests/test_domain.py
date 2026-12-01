"""Unit tests for domain value objects, entities, and domain services."""

from datetime import date, datetime, time
from decimal import Decimal
import unittest

from compulab.domain.entities import (
    Assistant,
    AttendanceRecord,
    Coordinator,
    Laboratory,
    Machine,
    MonthlyClosure,
    MonthlyPayrollLine,
    Reservation,
    Shift,
)
from compulab.domain.exceptions import (
    AuthorizationError,
    AvailabilityRejectedError,
    InactiveAssistantError,
    InvariantViolationError,
    LabClosedError,
    MachineUnavailableError,
    MonthClosureError,
    OverlapError,
    ReservationLimitError,
    StateConflictError,
    WeeklyCapExceededError,
)
from compulab.domain.services import (
    MachineReservationDomainService,
    PayrollConsolidationDomainService,
    ShiftAssignmentDomainService,
)
from compulab.domain.value_objects import (
    AssistantCategory,
    AssistantStatus,
    AvailabilityBlock,
    CoordinatorRole,
    Money,
    ReservationStatus,
    ShiftStatus,
    TariffPolicy,
    TimeSlot,
)


class ValueObjectsTests(unittest.TestCase):
    def test_timeslot_invariants_and_helpers(self) -> None:
        with self.assertRaises(InvariantViolationError):
            TimeSlot(date(2026, 11, 16), time(10, 0), time(10, 0))

        slot = TimeSlot(date(2026, 11, 21), time(18, 0), time(20, 30))
        self.assertEqual(slot.duration_hours(), Decimal("2.5"))
        self.assertTrue(slot.starts_at_or_after_18())
        self.assertTrue(slot.is_weekend())
        self.assertEqual(slot.iso_week(), (2026, 47))

        inner = TimeSlot(date(2026, 11, 21), time(18, 30), time(20, 0))
        self.assertTrue(slot.contains(inner))
        self.assertTrue(slot.overlaps_with(inner))

        adjacent = TimeSlot(date(2026, 11, 21), time(20, 30), time(21, 30))
        self.assertFalse(slot.overlaps_with(adjacent))

    def test_availability_and_money_and_tariff(self) -> None:
        block = AvailabilityBlock("LAB-1", 0, time(8, 0), time(12, 0))
        mon_slot = TimeSlot(date(2026, 11, 16), time(9, 0), time(11, 0))
        self.assertTrue(block.covers("LAB-1", mon_slot))
        self.assertFalse(block.covers("LAB-2", mon_slot))

        with self.assertRaises(InvariantViolationError):
            Money(-1, "CRC")

        m1 = Money("1000.005", "CRC")
        self.assertEqual(m1.amount, Decimal("1000.01"))

        policy = TariffPolicy(
            policy_id="TP-2026",
            effective_from=date(2026, 1, 1),
            rate_cat_a=Money("2000", "CRC"),
            rate_cat_b=Money("2500", "CRC"),
            surcharge_percent=Decimal("25"),
        )
        self.assertEqual(policy.surcharge_rate_for(AssistantCategory.CATEGORY_A), Money("2500.00", "CRC"))
        self.assertEqual(
            policy.calculate_pay(Decimal("3"), AssistantCategory.CATEGORY_B, is_surcharge=True),
            Money("9375.00", "CRC"),
        )


class EntitiesTests(unittest.TestCase):
    def test_coordinator_and_assistant_invariants(self) -> None:
        with self.assertRaises(InvariantViolationError):
            Coordinator("C1", "Ana", CoordinatorRole.LAB_COORDINATOR, None)
        with self.assertRaises(InvariantViolationError):
            Coordinator("C2", "Luis", CoordinatorRole.SUPPORT_COORDINATOR, "LAB-1")

        lab_coord = Coordinator("C1", "Ana", CoordinatorRole.LAB_COORDINATOR, "LAB-1")
        lab_coord.assert_can_manage_lab("LAB-1")
        with self.assertRaises(AuthorizationError):
            lab_coord.assert_can_manage_lab("LAB-2")

        assistant = Assistant("A1", "S1", "Carlos", AssistantCategory.CATEGORY_A, Decimal("12"))
        assistant.update_weekly_cap(15)
        self.assertEqual(assistant.weekly_hours_cap, Decimal("15"))
        assistant.resign()
        self.assertEqual(assistant.status, AssistantStatus.RESIGNED)
        with self.assertRaises(InactiveAssistantError):
            assistant.assert_active()

    def test_reservation_lifecycle_and_no_show(self) -> None:
        slot = TimeSlot(date(2026, 11, 18), time(10, 0), time(12, 0))
        res = Reservation(
            "R1",
            "LAB-1",
            "M1",
            "STU-1",
            slot,
            ReservationStatus.ACTIVE,
            created_at=datetime(2026, 11, 18, 9, 0),
        )
        self.assertTrue(res.is_occupying())
        self.assertFalse(res.is_no_show(datetime(2026, 11, 18, 10, 15)))
        self.assertTrue(res.is_no_show(datetime(2026, 11, 18, 10, 16)))

        res.release_no_show(datetime(2026, 11, 18, 10, 16))
        self.assertEqual(res.status, ReservationStatus.RELEASED_NO_SHOW)
        self.assertFalse(res.is_occupying())
        self.assertFalse(res.counts_toward_weekly_limit())


class DomainServicesTests(unittest.TestCase):
    def test_shift_assignment_rules(self) -> None:
        svc = ShiftAssignmentDomainService()
        coord = Coordinator("C1", "Ana", CoordinatorRole.LAB_COORDINATOR, "LAB-1")
        lab = Laboratory("LAB-1", "Lab 1", "Central", 20)
        block = AvailabilityBlock("LAB-1", 2, time(8, 0), time(16, 0))
        assistant = Assistant(
            "A1",
            "S1",
            "Carlos",
            AssistantCategory.CATEGORY_A,
            Decimal("6"),
            availability=(block,),
        )
        day = date(2026, 11, 18)  # Wednesday (weekday 2)

        s1 = svc.assign_shift(
            coord,
            lab,
            assistant,
            TimeSlot(day, time(8, 0), time(12, 0)),
            [],
            [],
            "SH-1",
        )
        self.assertFalse(s1.accepted_outside_availability)

        # Overlap on same lab
        with self.assertRaises(OverlapError):
            svc.assign_shift(
                coord,
                lab,
                assistant,
                TimeSlot(day, time(11, 0), time(13, 0)),
                [s1],
                [s1],
                "SH-2",
            )

        # Exceeds weekly cap (4h + 3h > 6h)
        with self.assertRaises(WeeklyCapExceededError):
            svc.assign_shift(
                coord,
                lab,
                assistant,
                TimeSlot(day, time(12, 0), time(15, 0)),
                [s1],
                [s1],
                "SH-3",
            )

        # Outside availability without override
        with self.assertRaises(AvailabilityRejectedError):
            svc.assign_shift(
                coord,
                lab,
                assistant,
                TimeSlot(day, time(16, 0), time(18, 0)),
                [s1],
                [s1],
                "SH-4",
                assistant_accepted_override=False,
            )

        # Outside availability WITH override succeeds
        s_override = svc.assign_shift(
            coord,
            lab,
            assistant,
            TimeSlot(day, time(16, 0), time(18, 0)),
            [s1],
            [s1],
            "SH-4",
            assistant_accepted_override=True,
        )
        self.assertTrue(s_override.accepted_outside_availability)

    def test_machine_reservation_rules(self) -> None:
        svc = MachineReservationDomainService()
        lab = Laboratory("LAB-1", "Lab 1", "Central", 10)
        machine = Machine("M1", "LAB-1", "PC-01")
        day = date(2026, 11, 18)
        now = datetime(2026, 11, 18, 7, 30)
        shift = Shift("SH-1", "LAB-1", "A1", TimeSlot(day, time(8, 0), time(14, 0)))

        # Lab closed outside shift
        with self.assertRaises(LabClosedError):
            svc.reserve_machine(
                "R1",
                lab,
                machine,
                "STU-1",
                TimeSlot(day, time(14, 0), time(16, 0)),
                now,
                [shift],
                [],
                [],
            )

        # Machine out of service
        machine.mark_out_of_service()
        with self.assertRaises(MachineUnavailableError):
            svc.reserve_machine(
                "R1",
                lab,
                machine,
                "STU-1",
                TimeSlot(day, time(8, 0), time(10, 0)),
                now,
                [shift],
                [],
                [],
            )
        machine.mark_repaired()

        # Weekly limit 6h enforcement
        prior = [
            Reservation(
                "P1",
                "LAB-1",
                "M2",
                "STU-1",
                TimeSlot(date(2026, 11, 16), time(8, 0), time(10, 0)),
                ReservationStatus.COMPLETED,
                now,
            ),
            Reservation(
                "P2",
                "LAB-1",
                "M2",
                "STU-1",
                TimeSlot(date(2026, 11, 16), time(10, 0), time(12, 0)),
                ReservationStatus.COMPLETED,
                now,
            ),
            Reservation(
                "P3",
                "LAB-1",
                "M2",
                "STU-1",
                TimeSlot(date(2026, 11, 17), time(8, 0), time(10, 0)),
                ReservationStatus.COMPLETED,
                now,
            ),
        ]
        with self.assertRaises(ReservationLimitError):
            svc.reserve_machine(
                "R2",
                lab,
                machine,
                "STU-1",
                TimeSlot(day, time(8, 0), time(9, 0)),
                now,
                [shift],
                [],
                prior,
            )

    def test_payroll_consolidation_weekly_cap_and_surcharge(self) -> None:
        svc = PayrollConsolidationDomainService()
        assistant = Assistant("A1", "S1", "Carlos", AssistantCategory.CATEGORY_A, Decimal("12"))
        policy = TariffPolicy(
            "TP-1",
            date(2026, 1, 1),
            Money("1000", "CRC"),
            Money("1500", "CRC"),
            Decimal("50"),
        )
        # Open record rejects closure
        open_rec = AttendanceRecord("AR-OPEN", "SH-1", "A1", "LAB-1", datetime(2026, 10, 5, 8, 0))
        with self.assertRaises(MonthClosureError):
            svc.consolidate_month(2026, 10, [assistant], [open_rec], policy)

        # Week 41 (2026-10-05..10-11): 6h regular + 4h surcharge + 5h regular -> 12h paid (6 reg, 4 sur, 2 reg) = 8 reg, 4 sur, 3 unpaid excess
        r1 = AttendanceRecord("AR-1", "S1", "A1", "LAB-1", datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 14, 0))
        r2 = AttendanceRecord("AR-2", "S2", "A1", "LAB-1", datetime(2026, 10, 7, 18, 0), datetime(2026, 10, 7, 22, 0))
        r3 = AttendanceRecord("AR-3", "S3", "A1", "LAB-1", datetime(2026, 10, 9, 8, 0), datetime(2026, 10, 9, 13, 0))

        shifts = {
            "S1": Shift(
                "S1", "LAB-1", "A1", TimeSlot(date(2026, 10, 5), time(8, 0), time(14, 0)), ShiftStatus.COMPLETED
            ),
            "S2": Shift(
                "S2", "LAB-1", "A1", TimeSlot(date(2026, 10, 7), time(18, 0), time(22, 0)), ShiftStatus.COMPLETED
            ),
            "S3": Shift(
                "S3", "LAB-1", "A1", TimeSlot(date(2026, 10, 9), time(8, 0), time(13, 0)), ShiftStatus.COMPLETED
            ),
        }

        lines, total_payout, total_excess = svc.consolidate_month(
            2026, 10, [assistant], [r3, r1, r2], policy, shifts_by_id=shifts
        )
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertEqual(line.regular_hours, Decimal("8"))
        self.assertEqual(line.surcharge_hours, Decimal("4"))
        self.assertEqual(line.unpaid_excess_hours, Decimal("3"))
        # 8*1000 + 4*1500 = 8000 + 6000 = 14000
        self.assertEqual(total_payout, Money("14000.00", "CRC"))
        self.assertEqual(total_excess, Decimal("3"))

        # Missing shift for a record is rejected
        with self.assertRaises(MonthClosureError):
            svc.consolidate_month(2026, 10, [assistant], [r1], policy, shifts_by_id={})

    def test_payroll_prior_week_records_consume_cap_but_are_not_paid(self) -> None:
        svc = PayrollConsolidationDomainService()
        assistant = Assistant("A1", "S1", "Carlos", AssistantCategory.CATEGORY_A, Decimal("10"))
        policy = TariffPolicy("TP-1", date(2026, 1, 1), Money("1000", "CRC"), Money("1500", "CRC"), Decimal("50"))
        # Mon 2026-11-30 (previous month) and Tue 2026-12-01 share ISO week 49
        prior = AttendanceRecord(
            "AR-P", "SP", "A1", "LAB-1", datetime(2026, 11, 30, 8, 0), datetime(2026, 11, 30, 15, 0)
        )
        current = AttendanceRecord(
            "AR-C", "SC", "A1", "LAB-1", datetime(2026, 12, 1, 8, 0), datetime(2026, 12, 1, 13, 0)
        )
        shifts = {"SC": Shift("SC", "LAB-1", "A1", TimeSlot(date(2026, 12, 1), time(8, 0), time(13, 0)))}

        lines, total_payout, total_excess = svc.consolidate_month(
            2026,
            12,
            [assistant],
            [current],
            policy,
            shifts_by_id=shifts,
            prior_week_records=[prior],
        )

        self.assertEqual(lines[0].regular_hours, Decimal("3"))
        self.assertEqual(lines[0].unpaid_excess_hours, Decimal("2"))
        self.assertEqual(total_payout, Money("3000.00", "CRC"))
        self.assertEqual(total_excess, Decimal("2"))

    def test_attendance_surcharge_follows_its_shift(self) -> None:
        shift = Shift("SH-1", "LAB-1", "A1", TimeSlot(date(2026, 10, 5), time(18, 0), time(21, 0)))
        early = AttendanceRecord(
            "AR-1", "SH-1", "A1", "LAB-1", datetime(2026, 10, 5, 17, 50), datetime(2026, 10, 5, 21, 0)
        )
        self.assertTrue(early.qualifies_for_surcharge(shift))
        other = Shift("SH-2", "LAB-1", "A1", TimeSlot(date(2026, 10, 6), time(8, 0), time(12, 0)))
        with self.assertRaises(InvariantViolationError):
            early.qualifies_for_surcharge(other)

    def test_tariff_policy_hash_and_single_rounding(self) -> None:
        p1 = TariffPolicy("TP-1", date(2026, 1, 1), Money("100.03", "CRC"), Money("200", "CRC"), Decimal("15"))
        p2 = TariffPolicy("TP-1", date(2026, 1, 1), Money("100.03", "CRC"), Money("200", "CRC"), Decimal("15"))
        self.assertEqual(p1, p2)
        self.assertEqual(hash(p1), hash(p2))
        self.assertEqual(len({p1, p2}), 1)
        # 100.03 * 1.15 * 3 = 345.1035 -> 345.10 (double rounding would give 115.03 * 3 = 345.09)
        self.assertEqual(
            p1.calculate_pay(Decimal("3"), AssistantCategory.CATEGORY_A, is_surcharge=True),
            Money("345.10", "CRC"),
        )

    def test_machine_state_conflict_and_reservation_early_checkin_and_shift_hours(self) -> None:
        machine = Machine("M-1", "LAB-1", "PC-01")
        with self.assertRaises(StateConflictError):
            machine.mark_repaired()
        machine.mark_out_of_service()
        with self.assertRaises(StateConflictError):
            machine.mark_out_of_service()
        machine.mark_repaired()

        # Reservation check-in window: earliest is start - 15 minutes
        res = Reservation(
            "R-EARLY",
            "LAB-1",
            "M-1",
            "STU-1",
            TimeSlot(date(2026, 11, 18), time(10, 0), time(12, 0)),
            ReservationStatus.ACTIVE,
            created_at=datetime(2026, 11, 18, 8, 0),
        )
        with self.assertRaises(StateConflictError):
            res.check_in(datetime(2026, 11, 18, 9, 44))
        res.check_in(datetime(2026, 11, 18, 9, 45))
        self.assertEqual(res.status, ReservationStatus.CHECKED_IN)

        # Shift operating hours 07:00-21:00 for SCHEDULED shifts, weekends allowed
        with self.assertRaises(InvariantViolationError):
            Shift("SH-EARLY", "LAB-1", "A1", TimeSlot(date(2026, 11, 18), time(6, 30), time(8, 0)))
        with self.assertRaises(InvariantViolationError):
            Shift("SH-LATE", "LAB-1", "A1", TimeSlot(date(2026, 11, 18), time(19, 0), time(21, 30)))
        sat_shift = Shift("SH-SAT", "LAB-1", "A1", TimeSlot(date(2026, 11, 21), time(7, 0), time(21, 0)))
        sun_shift = Shift("SH-SUN", "LAB-1", "A1", TimeSlot(date(2026, 11, 22), time(9, 0), time(13, 0)))
        self.assertTrue(sat_shift.qualifies_for_surcharge())
        self.assertTrue(sun_shift.qualifies_for_surcharge())

    def test_monthly_payroll_line_and_closure_invariants(self) -> None:
        policy = TariffPolicy("TP-1", date(2026, 1, 1), Money("2000", "CRC"), Money("2500", "CRC"), Decimal("25"))
        # Mismatched currency in MonthlyPayrollLine
        with self.assertRaises(InvariantViolationError):
            MonthlyPayrollLine(
                "A1",
                "Ana",
                AssistantCategory.CATEGORY_A,
                Decimal("4"),
                Decimal("0"),
                Decimal("0"),
                Money("2000", "CRC"),
                Money("2500", "USD"),
                Money("8000", "CRC"),
            )
        # Mismatched total_pay in MonthlyPayrollLine
        with self.assertRaises(InvariantViolationError):
            MonthlyPayrollLine(
                "A1",
                "Ana",
                AssistantCategory.CATEGORY_A,
                Decimal("4"),
                Decimal("0"),
                Decimal("0"),
                Money("2000", "CRC"),
                Money("2500", "CRC"),
                Money("9000", "CRC"),
            )

        line = MonthlyPayrollLine(
            "A1",
            "Ana",
            AssistantCategory.CATEGORY_A,
            Decimal("4"),
            Decimal("0"),
            Decimal("1"),
            Money("2000", "CRC"),
            Money("2500", "CRC"),
            Money("8000", "CRC"),
            student_id="20230001",
        )
        self.assertEqual(line.student_id, "20230001")

        # Duplicate assistant_id in MonthlyClosure
        with self.assertRaises(InvariantViolationError):
            MonthlyClosure(
                2026,
                10,
                datetime(2026, 11, 1, 8, 0),
                "C-SUP",
                policy,
                (line, line),
                Money("16000", "CRC"),
                Decimal("2"),
                "ref",
            )
        # Mismatched total_payout in MonthlyClosure
        with self.assertRaises(InvariantViolationError):
            MonthlyClosure(
                2026,
                10,
                datetime(2026, 11, 1, 8, 0),
                "C-SUP",
                policy,
                (line,),
                Money("7000", "CRC"),
                Decimal("1"),
                "ref",
            )
        # Mismatched total_excess_hours in MonthlyClosure
        with self.assertRaises(InvariantViolationError):
            MonthlyClosure(
                2026,
                10,
                datetime(2026, 11, 1, 8, 0),
                "C-SUP",
                policy,
                (line,),
                Money("8000", "CRC"),
                Decimal("0"),
                "ref",
            )
