"""Data passed between the IMAP layer, durable storage and notification sinks."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CardHead:
    """Headers of a discovered message; no body is fetched at this stage."""

    sender: str
    subject: str
    date: str
    message_id: str = ""


@dataclass(frozen=True, slots=True)
class Card:
    """A durable letter card shown by any frontend."""

    id: int
    epoch: int
    uid: int
    sender: str
    subject: str
    date: str
    received: float
    unread: bool
