"""Domain enumerations and value objects for CompuLab."""

from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum

from .exceptions import InvariantViolationError


def _require_non_empty(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvariantViolationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _to_decimal(value: Decimal | int | str, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise InvariantViolationError(f"{field_name} must be a valid decimal number.")
    try:
        return value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise InvariantViolationError(f"{field_name} must be a valid decimal number.") from exc


class AssistantCategory(str, Enum):
    """Academic assistant pay category."""

    CATEGORY_A = "A"
    CATEGORY_B = "B"


class AssistantStatus(str, Enum):
    """Lifecycle status of an assistant."""

    ACTIVE = "ACTIVE"
    RESIGNED = "RESIGNED"
    DISMISSED = "DISMISSED"


class CoordinatorRole(str, Enum):
    """Role of a coordinator within CompuLab."""

    SUPPORT_COORDINATOR = "SUPPORT_COORDINATOR"
    LAB_COORDINATOR = "LAB_COORDINATOR"


class MachineStatus(str, Enum):
    """Operational status of a lab workstation."""

    IN_SERVICE = "IN_SERVICE"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"


class ReservationStatus(str, Enum):
    """Lifecycle status of a machine reservation."""

    ACTIVE = "ACTIVE"
    CHECKED_IN = "CHECKED_IN"
    RELEASED_NO_SHOW = "RELEASED_NO_SHOW"
    CANCELLED_BY_SYSTEM = "CANCELLED_BY_SYSTEM"
    CANCELLED_BY_STUDENT = "CANCELLED_BY_STUDENT"
    COMPLETED = "COMPLETED"


class ShiftStatus(str, Enum):
    """Lifecycle status of an assistant shift."""

    SCHEDULED = "SCHEDULED"
    UNCOVERED = "UNCOVERED"
    COMPLETED = "COMPLETED"


class TimeSlot:
    """Immutable time window within a single calendar date."""

    def __init__(self, day_date: date, start_time: time, end_time: time) -> None:
        if not isinstance(day_date, date) or isinstance(day_date, datetime):
            raise InvariantViolationError("day_date must be a valid date.")
        if not isinstance(start_time, time) or not isinstance(end_time, time):
            raise InvariantViolationError("start_time and end_time must be valid times.")
        if end_time <= start_time:
            raise InvariantViolationError("end_time must be strictly after start_time.")
        self._day_date = day_date
        self._start_time = start_time
        self._end_time = end_time

    @property
    def day_date(self) -> date:
        return self._day_date

    @property
    def start_time(self) -> time:
        return self._start_time

    @property
    def end_time(self) -> time:
        return self._end_time

    def start_datetime(self) -> datetime:
        """Combine day_date and start_time into a datetime."""
        return datetime.combine(self._day_date, self._start_time)

    def end_datetime(self) -> datetime:
        """Combine day_date and end_time into a datetime."""
        return datetime.combine(self._day_date, self._end_time)

    def duration_hours(self) -> Decimal:
        """Return exact duration of the slot in hours."""
        delta_seconds = int((self.end_datetime() - self.start_datetime()).total_seconds())
        return Decimal(delta_seconds) / Decimal(3600)

    def overlaps_with(self, other: "TimeSlot") -> bool:
        """Return True when two slots are on the same day and strictly overlap."""
        if not isinstance(other, TimeSlot):
            raise InvariantViolationError("other must be a TimeSlot.")
        return (
            self._day_date == other._day_date
            and self._start_time < other._end_time
            and other._start_time < self._end_time
        )

    def contains(self, other: "TimeSlot") -> bool:
        """Return True when this slot completely covers other on the same day."""
        if not isinstance(other, TimeSlot):
            raise InvariantViolationError("other must be a TimeSlot.")
        return (
            self._day_date == other._day_date
            and self._start_time <= other._start_time
            and other._end_time <= self._end_time
        )

    def starts_at_or_after_18(self) -> bool:
        """Return True if the slot begins at or after 18:00."""
        return self._start_time >= time(18, 0)

    def is_weekend(self) -> bool:
        """Return True if the slot falls on Saturday or Sunday."""
        return self._day_date.weekday() >= 5

    def iso_week(self) -> tuple[int, int]:
        """Return (iso_year, iso_week) for the slot's date."""
        iso = self._day_date.isocalendar()
        return (iso.year, iso.week)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TimeSlot):
            return NotImplemented
        return (
            self._day_date == other._day_date
            and self._start_time == other._start_time
            and self._end_time == other._end_time
        )

    def __hash__(self) -> int:
        return hash((self._day_date, self._start_time, self._end_time))

    def __repr__(self) -> str:
        return (
            f"TimeSlot(day_date={self._day_date!r}, "
            f"start_time={self._start_time!r}, end_time={self._end_time!r})"
        )


class AvailabilityBlock:
    """Declared weekly availability block for an assistant in a specific lab."""

    def __init__(self, lab_id: str, weekday: int, start_time: time, end_time: time) -> None:
        cleaned_lab_id = _require_non_empty(lab_id, "lab_id")
        if isinstance(weekday, bool) or not isinstance(weekday, int) or not (0 <= weekday <= 6):
            raise InvariantViolationError("weekday must be an integer between 0 and 6.")
        if not isinstance(start_time, time) or not isinstance(end_time, time):
            raise InvariantViolationError("start_time and end_time must be valid times.")
        if end_time <= start_time:
            raise InvariantViolationError("end_time must be strictly after start_time.")
        self._lab_id = cleaned_lab_id
        self._weekday = weekday
        self._start_time = start_time
        self._end_time = end_time

    @property
    def lab_id(self) -> str:
        return self._lab_id

    @property
    def weekday(self) -> int:
        return self._weekday

    @property
    def start_time(self) -> time:
        return self._start_time

    @property
    def end_time(self) -> time:
        return self._end_time

    def covers(self, lab_id: str, slot: TimeSlot) -> bool:
        """Return True if this block covers the given lab and time slot."""
        if not isinstance(slot, TimeSlot):
            raise InvariantViolationError("slot must be a TimeSlot.")
        return (
            self._lab_id == lab_id
            and self._weekday == slot.day_date.weekday()
            and self._start_time <= slot.start_time
            and slot.end_time <= self._end_time
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, AvailabilityBlock):
            return NotImplemented
        return (
            self._lab_id == other._lab_id
            and self._weekday == other._weekday
            and self._start_time == other._start_time
            and self._end_time == other._end_time
        )

    def __hash__(self) -> int:
        return hash((self._lab_id, self._weekday, self._start_time, self._end_time))

    def __repr__(self) -> str:
        return (
            f"AvailabilityBlock(lab_id={self._lab_id!r}, weekday={self._weekday!r}, "
            f"start_time={self._start_time!r}, end_time={self._end_time!r})"
        )


class Money:
    """Non-negative monetary amount quantized to two decimal places."""

    _QUANT = Decimal("0.01")

    def __init__(self, amount: Decimal | int | str, currency: str = "CRC") -> None:
        decimal_amount = _to_decimal(amount, "amount")
        if decimal_amount < Decimal("0"):
            raise InvariantViolationError("Money amount cannot be negative.")
        cleaned_currency = _require_non_empty(currency, "currency")
        self._amount = decimal_amount.quantize(self._QUANT, rounding=ROUND_HALF_UP)
        self._currency = cleaned_currency

    @property
    def amount(self) -> Decimal:
        return self._amount

    @property
    def currency(self) -> str:
        return self._currency

    def add(self, other: "Money") -> "Money":
        """Return a new Money representing the sum of self and other."""
        if not isinstance(other, Money):
            raise InvariantViolationError("other must be a Money instance.")
        if self._currency != other._currency:
            raise InvariantViolationError(
                f"Cannot add different currencies: {self._currency} vs {other._currency}."
            )
        return Money(self._amount + other._amount, self._currency)

    def multiply(self, factor: Decimal | int | str) -> "Money":
        """Return a new Money scaled by a non-negative factor."""
        dec_factor = _to_decimal(factor, "factor")
        if dec_factor < Decimal("0"):
            raise InvariantViolationError("Multiplication factor cannot be negative.")
        return Money(self._amount * dec_factor, self._currency)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        return self._amount == other._amount and self._currency == other._currency

    def __hash__(self) -> int:
        return hash((self._amount, self._currency))

    def __repr__(self) -> str:
        return f"Money(amount={self._amount!r}, currency={self._currency!r})"


class TariffPolicy:
    """Effective hourly pay rates and surcharge rules for assistants."""

    def __init__(
        self,
        policy_id: str,
        effective_from: date,
        rate_cat_a: Money,
        rate_cat_b: Money,
        surcharge_percent: Decimal | int | str,
    ) -> None:
        cleaned_id = _require_non_empty(policy_id, "policy_id")
        if not isinstance(effective_from, date) or isinstance(effective_from, datetime):
            raise InvariantViolationError("effective_from must be a valid date.")
        if not isinstance(rate_cat_a, Money) or not isinstance(rate_cat_b, Money):
            raise InvariantViolationError("rate_cat_a and rate_cat_b must be Money instances.")
        if rate_cat_a.currency != rate_cat_b.currency:
            raise InvariantViolationError("Tariff rates must share the same currency.")
        dec_surcharge = _to_decimal(surcharge_percent, "surcharge_percent")
        if dec_surcharge < Decimal("0"):
            raise InvariantViolationError("surcharge_percent cannot be negative.")
        self._policy_id = cleaned_id
        self._effective_from = effective_from
        self._rate_cat_a = rate_cat_a
        self._rate_cat_b = rate_cat_b
        self._surcharge_percent = dec_surcharge

    @property
    def policy_id(self) -> str:
        return self._policy_id

    @property
    def effective_from(self) -> date:
        return self._effective_from

    @property
    def rate_cat_a(self) -> Money:
        return self._rate_cat_a

    @property
    def rate_cat_b(self) -> Money:
        return self._rate_cat_b

    @property
    def surcharge_percent(self) -> Decimal:
        return self._surcharge_percent

    def rate_for(self, category: AssistantCategory) -> Money:
        """Return base hourly rate for the assistant category."""
        if category == AssistantCategory.CATEGORY_A:
            return self._rate_cat_a
        if category == AssistantCategory.CATEGORY_B:
            return self._rate_cat_b
        raise InvariantViolationError(f"Unsupported assistant category: {category!r}")

    def surcharge_rate_for(self, category: AssistantCategory) -> Money:
        """Return hourly rate including night/weekend surcharge."""
        multiplier = Decimal("1") + (self._surcharge_percent / Decimal("100"))
        return self.rate_for(category).multiply(multiplier)

    def calculate_pay(
        self,
        hours: Decimal | int | str,
        category: AssistantCategory,
        is_surcharge: bool,
    ) -> Money:
        """Calculate pay for given hours, category, and surcharge flag."""
        dec_hours = _to_decimal(hours, "hours")
        if dec_hours < Decimal("0"):
            raise InvariantViolationError("hours cannot be negative.")
        base_rate = self.rate_for(category)
        if is_surcharge:
            multiplier = Decimal("1") + (self._surcharge_percent / Decimal("100"))
            return Money(base_rate.amount * multiplier * dec_hours, base_rate.currency)
        return Money(base_rate.amount * dec_hours, base_rate.currency)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TariffPolicy):
            return NotImplemented
        return (
            self._policy_id == other._policy_id
            and self._effective_from == other._effective_from
            and self._rate_cat_a == other._rate_cat_a
            and self._rate_cat_b == other._rate_cat_b
            and self._surcharge_percent == other._surcharge_percent
        )

    def __hash__(self) -> int:
        return hash(
            (
                self._policy_id,
                self._effective_from,
                self._rate_cat_a,
                self._rate_cat_b,
                self._surcharge_percent,
            )
        )

    def __repr__(self) -> str:
        return (
            f"TariffPolicy(policy_id={self._policy_id!r}, effective_from={self._effective_from!r}, "
            f"rate_cat_a={self._rate_cat_a!r}, rate_cat_b={self._rate_cat_b!r}, "
            f"surcharge_percent={self._surcharge_percent!r})"
        )
