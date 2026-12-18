"""Windows toast delivery; the only module in the project that touches WinRT."""

import logging
import webbrowser
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from rupost_core.config import Settings
from rupost_core.models import Card
from rupost_core.notifier import NotificationError, in_quiet_hours

log = logging.getLogger(__name__)

APP_NAME = "RuPost"
APP_ID = "Kaigorodov.RuPost.Desktop"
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


def registration_present(app_id: str = APP_ID) -> bool:
    """True when the app's AUMID already has an activator, which clicks require."""
    try:
        from windows_toasts.register_hkey_aumid import read_activator_clsid
    except Exception:
        return False
    return read_activator_clsid(app_id) is not None


def register(app_id: str = APP_ID, app_name: str = APP_NAME) -> None:
    """Register the AUMID and its activator for the current user; no admin needed."""
    from windows_toasts.register_hkey_aumid import register_hkey

    register_hkey(app_id, app_name, activator=True)


def unregister(app_id: str = APP_ID) -> None:
    from windows_toasts.register_hkey_aumid import unregister_hkey

    unregister_hkey(app_id)


class ToastNotifier:
    """Notifier implementation backed by Windows toast notifications."""

    def __init__(self, settings: Settings, toaster: Any = None):
        self.settings = settings
        self._toaster = toaster

    def _instance(self) -> Any:
        if self._toaster is None:
            self._toaster = self._interactable() or self._plain()
        return self._toaster

    def _plain(self) -> Any:
        from windows_toasts import WindowsToaster

        return WindowsToaster(APP_NAME)

    def _interactable(self) -> Any:
        """Clickable toasts need a registered AUMID; without it stay plain, not broken."""
        if not self.settings.web_url:
            return None
        if not registration_present():
            log.warning("Toast clicks are off: run the app once with --register")
            return None
        try:
            from windows_toasts import InteractableWindowsToaster

            toaster = InteractableWindowsToaster(APP_NAME, APP_ID)
            toaster.on_activated = self._activated
        except Exception as error:
            log.warning("Toast clicks are off (%s)", type(error).__name__)
            return None
        return toaster

    def _activated(self, _args: Any) -> None:
        # Runs on a COM thread: no IMAP, no database, only opening the browser.
        url = self.settings.web_url
        if not url:
            return
        try:
            webbrowser.open(url)
        except Exception:
            log.warning("Could not open the web client")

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
