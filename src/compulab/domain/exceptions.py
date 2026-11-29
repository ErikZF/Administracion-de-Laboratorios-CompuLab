"""Domain exceptions for CompuLab."""


class DomainError(Exception):
    """Base exception for all domain rule and invariant errors."""


class InvariantViolationError(DomainError):
    """Raised when an entity or value object invariant is violated."""


class StateConflictError(InvariantViolationError):
    """Raised when an operation is not allowed in the current state of an entity."""


class NotFoundError(DomainError):
    """Raised when an entity referenced by an operation does not exist."""


class AuthorizationError(DomainError):
    """Raised when an actor lacks permission for a domain operation."""


class OverlapError(DomainError):
    """Raised when two time-bound resources overlap illegally."""


class WeeklyCapExceededError(DomainError):
    """Raised when an assistant's weekly assigned hours cap is exceeded."""


class AvailabilityRejectedError(DomainError):
    """Raised when a shift falls outside an assistant's declared availability without override."""


class InactiveAssistantError(DomainError):
    """Raised when an operation requires an active assistant."""


class LabClosedError(DomainError):
    """Raised when a laboratory has no scheduled shift covering a requested slot."""


class MachineUnavailableError(DomainError):
    """Raised when a machine is out of service."""


class ReservationLimitError(DomainError):
    """Raised when a student's reservation count or weekly hours limit is exceeded."""


class MonthClosureError(DomainError):
    """Raised when a monthly payroll closure rule is violated."""


class AttendanceAlreadyOpenError(DomainError):
    """Raised when a check-in is attempted while an attendance record is still open."""


class AttendanceTooShortError(DomainError):
    """Raised when a check-out is attempted within the same minute as its check-in."""
