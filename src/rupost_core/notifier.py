"""Delivery sink contract. The core never imports a UI framework or a Windows module."""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from .config import Settings
from .models import Card


class NotificationError(Exception):
    """Delivery failed; the card stays pending in the outbox."""


class Notifier(Protocol):
    """What a frontend must provide: show cards, and report a fatal condition."""

    async def show(self, cards: Sequence[Card]) -> None: ...

    async def alert(self, text: str) -> None: ...


def in_quiet_hours(settings: Settings, moment: datetime | None = None) -> bool:
    """True when the local hour falls inside the configured quiet range."""
    start, end = settings.quiet_from, settings.quiet_to
    if start is None or end is None or start == end:
        return False
    hour = (moment or datetime.now()).hour
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end
