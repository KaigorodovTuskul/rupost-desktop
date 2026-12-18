"""Supervise the IMAP connection and turn discovered mail into durable cards."""

import asyncio
import logging
import random
import ssl
import threading
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from imapclient.exceptions import IMAPClientError

from .config import Settings
from .diagnostics import error_details
from .mail import MailAuthError, MailReader
from .storage import Store

log = logging.getLogger(__name__)

Alert = Callable[[str], Awaitable[None]]


def retry_delay(attempt: int) -> float:
    return min(5 * 2 ** min(attempt, 6), 300) + random.uniform(0, 1)


class MailWatcher:
    """Owns the only IMAP connection and the only executor that may block on it."""

    def __init__(
        self,
        settings: Settings,
        store: Store,
        reader: MailReader | None = None,
        alert: Alert | None = None,
    ):
        self.settings = settings
        self.store = store
        self.reader = reader if reader is not None else MailReader(settings)
        self.alert = alert
        self.account = settings.account_key
        self.state = "подключение"
        self.last_sync: datetime | None = None
        self.last_error: tuple[datetime, str] | None = None
        self.failures = 0
        self.recoveries = 0
        self.recovery_pending = False
        self.connected_at: float | None = None
        self.epoch_reset = False
        self.stopped = asyncio.Event()
        self.thread_stop = threading.Event()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rupost-imap")

    async def mail_call(self, method, *args):
        return await asyncio.get_running_loop().run_in_executor(self.executor, method, *args)

    async def synchronize(self) -> bool:
        epoch, baseline = await self.mail_call(self.reader.snapshot)
        if self.store.ensure_epoch(self.account, epoch, baseline) == "reset":
            self.epoch_reset = True
            log.warning("IMAP UIDVALIDITY changed; new baseline recorded")
        state = self.store.state(self.account)
        cursor, cards, more = await self.mail_call(self.reader.fetch_since, state["cursor"])
        self.store.enqueue(self.account, epoch, cursor, cards)
        self.last_sync = datetime.now(UTC)
        self.state = "IDLE" if self.reader.can_idle else "периодическая проверка"
        if self.recovery_pending:
            self.recoveries += 1
            self.recovery_pending = False
            log.info(
                "IMAP connection restored; mailbox synchronized (mode=%s)",
                "IDLE" if self.reader.can_idle else "polling",
            )
        return more

    async def wait_stop(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self.stopped.wait(), timeout=seconds)
        except TimeoutError:
            pass

    async def alert_auth(self) -> None:
        if self.alert is None:
            return
        try:
            await self.alert("RuPost отклонил вход. Обновите пароль в настройках приложения.")
        except Exception:
            # The sink may be broken too. Status and safe local logs remain available.
            log.warning("Could not deliver IMAP authentication alert")

    async def watch(self) -> None:
        attempt = 0
        while not self.stopped.is_set():
            try:
                self.connected_at = None
                await self.mail_call(self.reader.connect)
                self.connected_at = time.monotonic()
                log.info("IMAP connected (mode=%s)", "IDLE" if self.reader.can_idle else "polling")
                while not self.stopped.is_set():
                    more = await self.synchronize()
                    attempt = 0
                    if not more:
                        await self.mail_call(self.reader.wait, self.thread_stop)
            except MailAuthError:
                self.state = "нужны новые credentials"
                log.error("IMAP authentication rejected; automatic login retries stopped")
                await self.alert_auth()
                await self.stopped.wait()
            except (OSError, IMAPClientError, ValueError, KeyError) as error:
                self.failures += 1
                self.recovery_pending = True
                self.last_error = (datetime.now(UTC), type(error).__name__)
                if isinstance(error, ssl.SSLCertVerificationError):
                    self.state = "ошибка TLS; проверьте сертификат и ca_file"
                else:
                    self.state = "соединение недоступно; повторное подключение"
                delay = retry_delay(attempt)
                age = (
                    f"{time.monotonic() - self.connected_at:.1f}s"
                    if self.connected_at is not None
                    else "not_connected"
                )
                log.warning(
                    "IMAP operation failed (%s); phase=%s connection_age=%s retry_in=%.1fs %s",
                    type(error).__name__,
                    getattr(self.reader, "operation", "unknown"),
                    age,
                    delay,
                    error_details(error),
                )
                await self.mail_call(self.reader.close)
                await self.wait_stop(delay)
                attempt += 1

    async def read_card(self, epoch: int, uid: int):
        wake = getattr(self.reader, "wake", None)
        if wake is not None:
            wake.set()
        return await self.mail_call(self.reader.read_message, epoch, uid)

    def status(self) -> str:
        synced = (
            self.last_sync.strftime("%Y-%m-%d %H:%M:%S UTC") if self.last_sync else "ещё не было"
        )
        lines = [
            f"IMAP: {self.state}",
            f"Последняя проверка: {synced}",
            f"В ленте: {self.store.unread(self.account)} непрочитанных",
            f"Не показано: {self.store.pending(self.account)}",
            f"Уведомления: {'пауза' if self.store.paused(self.account) else 'включены'}",
        ]
        if self.epoch_reset:
            lines.append("UIDVALIDITY изменён: задана новая точка отсчёта.")
        if self.last_error:
            when, kind = self.last_error
            lines.append(f"Последняя ошибка: {kind}, {when:%Y-%m-%d %H:%M:%S} UTC")
            lines.append(f"Сбои/восстановления за запуск: {self.failures}/{self.recoveries}")
        return "\n".join(lines)

    async def close(self) -> None:
        self.stopped.set()
        self.thread_stop.set()
        # The single executor serializes cleanup after any in-flight socket operation.
        await self.mail_call(self.reader.close)
        self.executor.shutdown(wait=True)
