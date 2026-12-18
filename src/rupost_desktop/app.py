"""Qt application: one event loop, one IMAP thread, one window."""

import asyncio
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from rupost_core.config import ConfigError, Settings
from rupost_core.models import Card
from rupost_core.outbox import Outbox
from rupost_core.storage import InstanceLock, Store
from rupost_core.watcher import MailWatcher

from . import settings_file
from .toast import ToastNotifier

log = logging.getLogger(__name__)


class UiNotifier:
    """Delivers toasts and keeps the window in sync with the outbox."""

    def __init__(self, settings: Settings, window) -> None:
        self.toast = ToastNotifier(settings)
        self.window = window

    def apply(self, settings: Settings) -> None:
        self.toast.settings = settings

    async def show(self, cards: Sequence[Card]) -> None:
        await self.toast.show(cards)
        self.window.refresh()

    async def alert(self, text: str) -> None:
        await self.toast.alert(text)
        self.window.set_state(text)


def message(text: str, window=None) -> None:
    from PySide6.QtWidgets import QMessageBox

    QMessageBox.information(window, "RuPost", text)


def ask_settings(config: Path, current: Settings | None, first_run: bool) -> Settings | None:
    """Show the form, save on success, and return the chosen settings."""
    from PySide6.QtWidgets import QDialog

    from .dialogs import SettingsDialog

    dialog = SettingsDialog(current, first_run=first_run)
    if dialog.exec() != QDialog.Accepted:
        return None
    chosen = dialog.result_settings()
    if chosen is None:
        return None
    try:
        settings_file.save(config, chosen)
    except Exception as error:
        log.warning("Could not save settings (%s)", type(error).__name__)
        message("Настройки применены, но сохранить файл не удалось.")
    return chosen


def resolve_settings(config: Path) -> Settings | None:
    """Load, or ask on first run and when the stored password is gone."""
    current: Settings | None = None
    if config.exists():
        try:
            current = settings_file.load(config)
        except ConfigError as error:
            message(f"Файл настроек отклонён: {error}")
        else:
            if current.email_pass:
                return current
    return ask_settings(config, current, first_run=current is None)


def edit_settings(window, config: Path, notifier: UiNotifier) -> None:
    previous = window.settings
    chosen = ask_settings(config, previous, first_run=False)
    if chosen is None:
        return
    changed = (
        chosen.imap_server,
        chosen.imap_port,
        chosen.imap_folder,
        chosen.email_user,
        chosen.email_pass,
    ) != (
        previous.imap_server,
        previous.imap_port,
        previous.imap_folder,
        previous.email_user,
        previous.email_pass,
    )
    window.settings = chosen
    notifier.apply(chosen)
    window.refresh()
    if changed:
        message("Настройки почты применятся после перезапуска приложения.", window)


async def amain(app, settings: Settings, config: Path) -> int:
    from .window import MainWindow

    lock = InstanceLock(settings.data_path)
    try:
        lock.__enter__()
    except RuntimeError:
        message("RuPost уже запущен: закройте второе окно или значок в трее.")
        return 0
    store = Store(settings.data_path)
    window = MainWindow(settings, store)
    notifier = UiNotifier(settings, window)
    watcher = MailWatcher(settings, store, alert=notifier.alert)
    outbox = Outbox(settings, store, notifier, watcher.stopped)
    window.status_provider = watcher.status
    window.settings_requested.connect(lambda: edit_settings(window, config, notifier))
    window.pause_changed.connect(lambda value: store.pause(settings.account_key, value))
    finished = asyncio.Event()
    window.quit_requested.connect(finished.set)
    app.aboutToQuit.connect(finished.set)
    tasks = [
        asyncio.create_task(watcher.watch(), name="imap-watch"),
        asyncio.create_task(outbox.deliver(), name="outbox-delivery"),
    ]
    log.info("Desktop runtime started")
    window.show()
    try:
        await finished.wait()
    finally:
        watcher.stopped.set()
        watcher.thread_stop.set()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await watcher.close()
        window.quit()
        store.close()
        lock.__exit__()
        log.info("Desktop runtime stopped")
    return 0


def run(config: Path | None = None) -> int:
    """Qt and asyncio share the main thread; blocking IMAP stays in its own executor."""
    import qasync
    from PySide6.QtWidgets import QApplication

    from .logsetup import configure_logging

    path = config or settings_file.default_config_path()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("RuPost")
    from .window import app_icon

    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    with loop:
        settings = resolve_settings(path)
        if settings is None:
            return 0
        configure_logging(settings)
        return loop.run_until_complete(amain(app, settings, path))
