import asyncio

from rupost_core.models import CardHead
from rupost_core.outbox import FAILED, PAUSED, SHOWN, WAITING, Outbox

HEAD = CardHead("Alice <alice@example.invalid>", "subject", "")


class Recording:
    def __init__(self, failures=0):
        self.batches = []
        self.failures = failures

    async def show(self, cards):
        if self.failures:
            self.failures -= 1
            raise RuntimeError("sink unavailable")
        self.batches.append([card.uid for card in cards])

    async def alert(self, text):
        self.batches.append(text)


def outbox_for(settings, store, notifier, batch=5):
    return Outbox(settings, store, notifier, asyncio.Event(), batch=batch)


async def test_failed_delivery_keeps_cards_pending(settings, store):
    account = settings.account_key
    store.ensure_epoch(account, 1, 0)
    store.enqueue(account, 1, 1, [(1, HEAD)])
    notifier = Recording(failures=1)
    outbox = outbox_for(settings, store, notifier)
    assert await outbox.flush() == FAILED
    assert store.pending(account) == 1
    assert await outbox.flush() == SHOWN
    assert store.pending(account) == 0
    assert notifier.batches == [[1]]


async def test_each_card_is_shown_once_across_restarts(settings, store):
    account = settings.account_key
    store.ensure_epoch(account, 1, 0)
    store.enqueue(account, 1, 2, [(1, HEAD), (2, HEAD)])
    notifier = Recording()
    assert await outbox_for(settings, store, notifier, batch=1).flush() == SHOWN
    assert await outbox_for(settings, store, notifier, batch=1).flush() == SHOWN
    assert await outbox_for(settings, store, notifier, batch=1).flush() == WAITING
    assert notifier.batches == [[1], [2]]
    assert len(store.feed(account)) == 2


async def test_batch_size_limits_one_toast(settings, store):
    account = settings.account_key
    store.ensure_epoch(account, 1, 0)
    store.enqueue(account, 1, 7, [(uid, HEAD) for uid in range(1, 8)])
    notifier = Recording()
    outbox = outbox_for(settings, store, notifier, batch=5)
    assert await outbox.flush() == SHOWN
    assert notifier.batches == [[1, 2, 3, 4, 5]]
    assert store.pending(account) == 2


async def test_paused_mailbox_holds_notifications(settings, store):
    account = settings.account_key
    store.ensure_epoch(account, 1, 0)
    store.enqueue(account, 1, 1, [(1, HEAD)])
    store.pause(account, True)
    notifier = Recording()
    assert await outbox_for(settings, store, notifier).flush() == PAUSED
    assert store.pending(account) == 1
    assert notifier.batches == []
