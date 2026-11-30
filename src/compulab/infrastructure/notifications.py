"""Notification port adapters."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SentNotification:
    """Captured notification payload."""

    recipient_id: str
    subject: str
    body: str


class InMemoryNotificationAdapter:
    """In-memory adapter recording all outgoing notifications."""

    def __init__(self) -> None:
        self._sent: list[SentNotification] = []

    @property
    def sent(self) -> list[SentNotification]:
        return list(self._sent)

    def notify(self, recipient_id: str, subject: str, body: str) -> None:
        """Record a sent notification."""
        self._sent.append(
            SentNotification(recipient_id=recipient_id, subject=subject, body=body)
        )

    def list_for_recipient(self, recipient_id: str) -> list[SentNotification]:
        """Return notifications addressed to a specific recipient."""
        return [n for n in self._sent if n.recipient_id == recipient_id]

    for_recipient = list_for_recipient

    def clear(self) -> None:
        """Clear recorded notifications."""
        self._sent.clear()


# Backwards-compatible alias for unit tests.
SpyNotificationAdapter = InMemoryNotificationAdapter
