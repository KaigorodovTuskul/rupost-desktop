"""Step 2 probe: prove that IMAP IDLE and Windows toasts coexist in one process."""

import asyncio
import getpass
import logging
import sys
from collections.abc import Sequence

from rupost_core.config import Settings
from rupost_core.models import Card
from rupost_core.outbox import Outbox
from rupost_core.storage import InstanceLock, Store
from rupost_core.watcher import MailWatcher

from .toast import ToastNotifier

log = logging.getLogger(__name__)

STATUS_EVERY = 30.0


class ConsoleNotifier:
    """Dry run: print the card instead of showing a toast."""

    async def show(self, cards: Sequence[Card]) -> None:
        for card in cards:
            print(f"[{card.id}] {card.sender} — {card.subject}")

    async def alert(self, text: str) -> None:
        print(f"alert: {text}", file=sys.stderr)


def with_password(settings: Settings) -> Settings:
    """Ask once for the mailbox password; it is never written to disk."""
    if settings.email_pass:
        return settings
    return settings.with_password(getpass.getpass(f"Пароль для {settings.email_user}: "))


def self_test(settings: Settings) -> int:
    """Prove the frozen build has a working toast stack, without showing anything."""
    from rupost_core.models import Card

    from .toast import audio_for, title_and_body

    sample = Card(
        id=1,
        epoch=1,
        uid=1,
        sender="Alice <alice@example.invalid>",
        subject="Проверка сборки",
        date="",
        received=0.0,
        unread=True,
    )
    try:
        from windows_toasts import Toast

        title, body = title_and_body([sample], settings.hide_subject)
        Toast(text_fields=[title, body], audio=audio_for(settings))
    except Exception as error:
        print(f"WinRT недоступен в этой сборке: {type(error).__name__}", file=sys.stderr)
        return 1
    print("WinRT-тост собирается; звук: " + settings.sound)

    from .toast import ToastNotifier

    clickable = type(ToastNotifier(settings)._instance()).__name__ == "InteractableWindowsToaster"
    if clickable:
        print("Клик по тосту: включён")
    elif not settings.web_url:
        print("Клик по тосту: выключен, не задан web_url")
    else:
        print("Клик по тосту: выключен, нужна регистрация --register")
    return 0


async def probe(settings: Settings, seconds: float, dry_run: bool) -> int:
    notifier = ConsoleNotifier() if dry_run else ToastNotifier(settings)
    with InstanceLock(settings.data_path):
        store = Store(settings.data_path)
        watcher = MailWatcher(settings, store, alert=notifier.alert)
        outbox = Outbox(settings, store, notifier, watcher.stopped)
        tasks = [
            asyncio.create_task(watcher.watch(), name="imap-watch"),
            asyncio.create_task(outbox.deliver(), name="outbox-delivery"),
        ]
        try:
            print(f"Слушаю {settings.imap_folder} на {settings.imap_server}. Ctrl+C — выход.")
            deadline = asyncio.get_running_loop().time() + seconds if seconds > 0 else None
            while True:
                now = asyncio.get_running_loop().time()
                remaining = None if deadline is None else deadline - now
                if remaining is not None and remaining <= 0:
                    break
                try:
                    await asyncio.wait_for(
                        watcher.stopped.wait(),
                        timeout=STATUS_EVERY if remaining is None else min(STATUS_EVERY, remaining),
                    )
                except TimeoutError:
                    print(watcher.status(), flush=True)
        finally:
            watcher.stopped.set()
            watcher.thread_stop.set()
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await watcher.close()
        print(watcher.status())
        print(f"Лента: {len(store.feed(watcher.account))} писем; доставка: {outbox.state}")
        store.close()
    return 0
