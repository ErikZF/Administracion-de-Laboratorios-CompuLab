"""Clock port implementations."""

from datetime import datetime, timedelta


class FakeClock:
    """Deterministic controllable clock for tests and simulations."""

    def __init__(self, initial_time: datetime) -> None:
        self._current_time = initial_time

    def now(self) -> datetime:
        """Return the configured current datetime."""
        return self._current_time

    def set_time(self, new_time: datetime) -> None:
        """Set the clock to an explicit datetime."""
        self._current_time = new_time

    def advance(self, delta: timedelta) -> datetime:
        """Advance the clock by delta and return the new datetime."""
        self._current_time = self._current_time + delta
        return self._current_time


class SystemClock:
    """Real wall-clock adapter for production runtime."""

    def now(self) -> datetime:
        """Return current local system datetime."""
        return datetime.now()
