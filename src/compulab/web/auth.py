"""Authentication credential verification and signed Bearer tokens for CompuLab web API."""

from dataclasses import dataclass

from werkzeug.security import check_password_hash, generate_password_hash

from compulab.domain.value_objects import CoordinatorRole
from compulab.web.seed import AppContainer

_AUTH_TOKEN_SALT = "compulab-auth-v1"


def issue_auth_token(secret_key: str, role: str, persona_id: str) -> str:
    """Issue a signed, timed Bearer token for an authenticated persona."""
    from itsdangerous import URLSafeTimedSerializer

    serializer = URLSafeTimedSerializer(secret_key, salt=_AUTH_TOKEN_SALT)
    return serializer.dumps({"role": role, "persona_id": persona_id})


def verify_auth_token(
    secret_key: str,
    token: str,
    max_age: int = 28800,
) -> dict[str, str] | None:
    """Verify a signed Bearer token and return {'role', 'persona_id'} or None."""
    if not token or not isinstance(token, str):
        return None
    from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

    serializer = URLSafeTimedSerializer(secret_key, salt=_AUTH_TOKEN_SALT)
    try:
        data = serializer.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("role"), str)
        or not isinstance(data.get("persona_id"), str)
        or not data["role"]
        or not data["persona_id"]
    ):
        return None
    return {"role": data["role"], "persona_id": data["persona_id"]}

# Standard demo password for seeded accounts (never exposed via /api/state).
DEFAULT_DEMO_PASSWORD = "compulab123"

_DEMO_PASSWORD_HASHES: dict[str, str] = {
    "202401001": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202401002": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202401003": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202401004": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202401005": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202310142": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202208915": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202405310": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "202099999": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "A-01": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "A-02": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "A-03": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "A-INACTIVE": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "C-SUP": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "C-C1": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "C-C2": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "C-SJ1": generate_password_hash(DEFAULT_DEMO_PASSWORD),
    "C-SJ2": generate_password_hash(DEFAULT_DEMO_PASSWORD),
}


def get_default_password_hashes() -> dict[str, str]:
    """Return a copy of the seeded user_id -> password_hash map."""
    return dict(_DEMO_PASSWORD_HASHES)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Result of a successful credential check."""

    role: str
    persona_id: str
    full_name: str


def authenticate_user(
    container: AppContainer,
    identifier: str,
    password: str,
) -> AuthenticatedUser | None:
    """Verify identifier (ID or institutional email) and password against seeded users."""
    query = identifier.strip().lower()
    if not query or not password:
        return None

    matched_role: str | None = None
    matched_id: str | None = None
    matched_name: str | None = None

    coordinators = (
        container.coordinator_repo.list_by_role(CoordinatorRole.SUPPORT_COORDINATOR)
        + container.coordinator_repo.list_by_role(CoordinatorRole.LAB_COORDINATOR)
    )
    for coord in coordinators:
        if coord.coordinator_id.lower() == query or (
            coord.email and coord.email.lower() == query
        ):
            matched_role = (
                "support"
                if coord.role == CoordinatorRole.SUPPORT_COORDINATOR
                else "coordinator"
            )
            matched_id = coord.coordinator_id
            matched_name = coord.full_name
            break

    if matched_id is None:
        for assistant in container.assistant_repo.list_all():
            if assistant.assistant_id.lower() == query or (
                assistant.email and assistant.email.lower() == query
            ):
                matched_role = "assistant"
                matched_id = assistant.assistant_id
                matched_name = assistant.full_name
                break

    if matched_id is None:
        for student in container.students:
            if student.student_id.lower() == query or (
                student.email and student.email.lower() == query
            ):
                matched_role = "student"
                matched_id = student.student_id
                matched_name = student.full_name
                break

    if matched_id is None or matched_role is None or matched_name is None:
        return None

    pw_hash = (
        container.db.get_password_hash(matched_id)
        if container.db is not None
        else _DEMO_PASSWORD_HASHES.get(matched_id)
    )
    if not pw_hash or not check_password_hash(pw_hash, password):
        return None

    return AuthenticatedUser(
        role=matched_role,
        persona_id=matched_id,
        full_name=matched_name,
    )
