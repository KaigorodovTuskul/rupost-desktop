import sqlite3

import pytest

from rupost_core.models import CardHead
from rupost_core.storage import InstanceLock, Store

HEAD = CardHead("Alice <alice@example.invalid>", "subject", "Tue, 1 Jan 2030 10:00:00 +0000")


def test_restart_keeps_cursor_feed_pause_and_notified_state(tmp_path):
    path = tmp_path / "state.sqlite3"
    first = Store(path)
    assert first.ensure_epoch("account", 100, 10) == "initial"
    first.enqueue("account", 100, 12, [(11, HEAD), (12, HEAD)])
    assert [card.uid for card in first.pending_cards("account", 5)] == [11, 12]
    first.mark_notified([first.pending_cards("account", 5)[0].id])
    first.pause("account", True)
    first.close()
    second = Store(path)
    try:
        assert second.state("account")["cursor"] == 12
        assert second.paused("account")
        assert second.pending("account") == 1
        assert [card.uid for card in second.pending_cards("account", 5)] == [12]
        assert [card.uid for card in second.feed("account")] == [12, 11]
        assert second.unread("account") == 2
    finally:
        second.close()


def test_unique_uid_scoped_by_epoch_and_account(store):
    store.ensure_epoch("a", 1, 0)
    store.ensure_epoch("b", 1, 0)
    for _ in range(2):
        store.enqueue("a", 1, 1, [(1, HEAD)])
    store.enqueue("b", 1, 1, [(1, HEAD)])
    assert store.pending("a") == 1
    assert store.pending("b") == 1
    assert store.ensure_epoch("a", 2, 99) == "reset"
    assert store.pending("a") == 0
    assert store.state("a")["cursor"] == 99
    assert store.pending("b") == 1
    assert store.feed("a") == []
    assert store.unread("a") == 0


def test_cards_and_cursor_are_atomic_on_disk_failure(store):
    store.ensure_epoch("a", 1, 0)
    store.db.execute(
        "CREATE TRIGGER fail_insert BEFORE INSERT ON inbox "
        "WHEN NEW.uid=2 BEGIN SELECT RAISE(ABORT,'simulated disk failure'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        store.enqueue("a", 1, 2, [(1, HEAD), (2, HEAD)])
    assert store.state("a")["cursor"] == 0
    assert store.pending("a") == 0


def test_reading_state_is_local_only(store):
    store.ensure_epoch("a", 1, 0)
    store.enqueue("a", 1, 2, [(1, HEAD), (2, HEAD)])
    card = store.card("a", store.feed("a")[0].id)
    assert card is not None and card.unread
    store.mark_read("a", card.id)
    assert store.unread("a") == 1
    store.mark_all_read("a")
    assert store.unread("a") == 0


def test_pruning_keeps_undelivered_cards(store):
    store.ensure_epoch("a", 1, 0)
    store.enqueue("a", 1, 3, [(1, HEAD), (2, HEAD), (3, HEAD)])
    cards = store.pending_cards("a", 5)
    store.mark_notified([cards[0].id, cards[1].id])
    store.prune("a", keep=2)
    assert store.pending("a") == 1
    assert store.db.execute("SELECT COUNT(*) FROM inbox").fetchone()[0] == 2


def test_second_instance_rejected_and_lock_released(tmp_path):
    path = tmp_path / "state.sqlite3"
    with InstanceLock(path), pytest.raises(RuntimeError):
        with InstanceLock(path):
            pytest.fail("second instance acquired the lock")
    with InstanceLock(path):
        pass
