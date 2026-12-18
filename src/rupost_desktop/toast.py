"""Windows toast delivery; the only module in the project that touches WinRT."""

import logging
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from rupost_core.config import Settings
from rupost_core.models import Card
from rupost_core.notifier import NotificationError, in_quiet_hours

log = logging.getLogger(__name__)

APP_NAME = "RuPost"
MAX_TITLE = 120
MAX_BODY = 200


def clamp(value: str, limit: int) -> str:
    value = " ".join(str(value).split())
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def title_and_body(cards: Sequence[Card], hide_subject: bool) -> tuple[str, str]:
    """The sender is always visible; the setting only hides the subject."""
    if len(cards) > 1:
        return f"Новых писем: {len(cards)}", clamp(cards[-1].sender, MAX_BODY)
    card = cards[0]
    sender = clamp(card.sender, MAX_BODY)
    if hide_subject:
        return f"Новое письмо в {APP_NAME}", sender
    return clamp(card.subject, MAX_TITLE) or "Без темы", sender


def audio_for(settings: Settings, moment: datetime | None = None) -> Any:
    """Toast audio follows the sound setting and stays silent during quiet hours."""
    from windows_toasts import AudioSource, ToastAudio

    if settings.sound == "silent" or in_quiet_hours(settings, moment):
        return ToastAudio(silent=True)
    return ToastAudio(sound=AudioSource.Mail if settings.sound == "mail" else AudioSource.Default)


class ToastNotifier:
    """Notifier implementation backed by Windows toast notifications."""

    def __init__(self, settings: Settings, toaster: Any = None):
        self.settings = settings
        self._toaster = toaster

    def _instance(self) -> Any:
        if self._toaster is None:
            try:
                from windows_toasts import WindowsToaster
            except Exception as error:
                raise NotificationError("Библиотека Windows-Toasts недоступна") from error
            self._toaster = WindowsToaster(APP_NAME)
        return self._toaster

    def _build(self, title: str, body: str) -> Any:
        from windows_toasts import Toast

        return Toast(text_fields=[title, body], audio=audio_for(self.settings))

    def _show(self, title: str, body: str) -> None:
        try:
            toast = self._build(title, body)
        except NotificationError:
            raise
        except Exception as error:
            raise NotificationError("Не удалось подготовить уведомление") from error
        try:
            self._instance().show_toast(toast)
        except NotificationError:
            raise
        except Exception as error:
            raise NotificationError("Не удалось показать уведомление") from error

    async def show(self, cards: Sequence[Card]) -> None:
        if not cards:
            return
        title, body = title_and_body(cards, self.settings.hide_subject)
        self._show(title, body)

    async def alert(self, text: str) -> None:
        self._show(f"{APP_NAME}: требуется внимание", clamp(text, MAX_BODY))
