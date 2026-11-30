"""Institutional student directory adapters."""

from compulab.domain.ports import StudentProfile


class StaticIdentityDirectory:
    """In-memory institutional directory backed by a static student list."""

    def __init__(self, profiles: list[StudentProfile] | None = None) -> None:
        self._students: dict[str, StudentProfile] = {
            profile.student_id: profile for profile in (profiles or [])
        }

    def register(self, profile: StudentProfile) -> None:
        """Register or update a student profile."""
        self._students[profile.student_id] = profile

    def get_student(self, student_id: str) -> StudentProfile | None:
        """Look up a student profile by institutional ID."""
        return self._students.get(student_id)


# Backwards-compatible alias for unit tests.
FakeIdentityDirectory = StaticIdentityDirectory
