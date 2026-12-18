"""Hand pending cards to a notifier sink; a failed delivery keeps them pending."""

import asyncio
import logging

from .config import Settings
from .notifier import Notifier
from .storage import Store

log = logging.getLogger(__name__)

SHOWN = "shown"
WAITING = "waiting"
FAILED = "failed"
PAUSED = "paused"

BATCH = 5
IDLE_POLL = 1.0
RETRY_DELAY = 5.0
AFTER_DELIVERY = 0.5


class Outbox:
    """Delivers newly discovered cards once, in order, surviving restarts."""

    def __init__(
        self,
        settings: Settings,
        store: Store,
        notifier: Notifier,
        stopped: asyncio.Event,
        batch: int = BATCH,
    ):
        self.settings = settings
        self.store = store
        self.notifier = notifier
        self.stopped = stopped
        self.batch = batch
        self.account = settings.account_key
        self.state = "ожидание"

    async def wait_stop(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self.stopped.wait(), timeout=seconds)
        except TimeoutError:
            pass

    async def flush(self) -> str:
        """Show one batch, if any. Returns what happened, so callers can pace themselves."""
        if self.store.paused(self.account):
            self.state = "пауза"
            return PAUSED
        cards = self.store.pending_cards(self.account, self.batch)
        if not cards:
            self.state = "ожидание"
            return WAITING
        try:
            await self.notifier.show(cards)
        except Exception as error:
            # The feed remains the source of truth; nothing is marked as shown.
            self.state = "не удалось показать; повтор"
            log.warning(
                "Notification delivery failed (%s); cards stay pending", type(error).__name__
            )
            return FAILED
        self.store.mark_notified([card.id for card in cards])
        self.store.prune(self.account)
        self.state = "показано"
        return SHOWN

    async def deliver(self) -> None:
        while not self.stopped.is_set():
            result = await self.flush()
            if result == FAILED:
                await self.wait_stop(RETRY_DELAY)
            elif result == SHOWN:
                await self.wait_stop(AFTER_DELIVERY)
            else:
                await self.wait_stop(IDLE_POLL)
