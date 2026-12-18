"""Durable local state: mailbox cursor, letter cards and the single-instance lock."""

import os
import sqlite3
import time
from collections.abc import Sequence
from pathlib import Path

from .models import Card, CardHead


class InstanceLock:
    """Prevent two local instances from consuming the same database."""

    def __init__(self, path: Path):
        self.path = Path(str(path) + ".lock")
        self.file = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("a+b")
        if self.file.seek(0, 2) == 0:
            self.file.write(b"\0")
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            self.file = None
            raise RuntimeError("Другой экземпляр уже использует DATA_PATH") from None
        return self

    def __exit__(self, *args):
        if self.file is not None:
            self.file.close()
            self.file = None


def _card(row: sqlite3.Row) -> Card:
    return Card(
        id=row["id"],
        epoch=row["epoch"],
        uid=row["uid"],
        sender=row["sender"],
        subject=row["subject"],
        date=row["letter_date"],
        received=row["received"],
        unread=bool(row["unread"]),
    )


class Store:
    """All calls belong to the asyncio thread, like the rest of the runtime."""

    def __init__(self, path: Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=5)
        if os.name != "nt":
            os.chmod(path, 0o600)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS mailbox (
                account TEXT PRIMARY KEY,
                epoch INTEGER NOT NULL,
                cursor INTEGER NOT NULL,
                paused INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS inbox (
                id INTEGER PRIMARY KEY,
                account TEXT NOT NULL,
                epoch INTEGER NOT NULL,
                uid INTEGER NOT NULL,
                sender TEXT NOT NULL,
                subject TEXT NOT NULL,
                letter_date TEXT NOT NULL,
                received REAL NOT NULL,
                unread INTEGER NOT NULL DEFAULT 1,
                notified INTEGER NOT NULL DEFAULT 0,
                UNIQUE(account, epoch, uid)
            );
            CREATE INDEX IF NOT EXISTS feed_inbox ON inbox(account, notified, id);
            """
        )

    def close(self) -> None:
        self.db.close()

    def state(self, account: str) -> sqlite3.Row | None:
        return self.db.execute("SELECT * FROM mailbox WHERE account=?", (account,)).fetchone()

    def ensure_epoch(self, account: str, epoch: int, baseline: int) -> str:
        old = self.state(account)
        with self.db:
            if old is None:
                self.db.execute(
                    "INSERT INTO mailbox(account,epoch,cursor) VALUES(?,?,?)",
                    (account, epoch, baseline),
                )
                return "initial"
            if old["epoch"] != epoch:
                self.db.execute(
                    "UPDATE mailbox SET epoch=?,cursor=? WHERE account=?",
                    (epoch, baseline, account),
                )
                self.db.execute(
                    "UPDATE inbox SET unread=0,notified=1 WHERE account=? AND epoch<>?",
                    (account, epoch),
                )
                return "reset"
        return "existing"

    def enqueue(
        self, account: str, epoch: int, cursor: int, cards: Sequence[tuple[int, CardHead]]
    ) -> None:
        # A discovered UID is never checkpointed without its card.
        with self.db:
            state = self.state(account)
            if state is None or state["epoch"] != epoch:
                raise ValueError("Mailbox epoch changed")
            now = time.time()
            for uid, head in cards:
                self.db.execute(
                    "INSERT OR IGNORE INTO inbox"
                    "(account,epoch,uid,sender,subject,letter_date,received) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (account, epoch, uid, head.sender, head.subject, head.date, now),
                )
            self.db.execute(
                "UPDATE mailbox SET cursor=MAX(cursor,?) WHERE account=?", (cursor, account)
            )

    def pending_cards(self, account: str, limit: int) -> list[Card]:
        rows = self.db.execute(
            "SELECT i.* FROM inbox i JOIN mailbox m "
            "ON m.account=i.account AND m.epoch=i.epoch "
            "WHERE i.account=? AND i.notified=0 ORDER BY i.id LIMIT ?",
            (account, limit),
        ).fetchall()
        return [_card(row) for row in rows]

    def mark_notified(self, ids: Sequence[int]) -> None:
        with self.db:
            self.db.executemany(
                "UPDATE inbox SET notified=1 WHERE id=?", [(value,) for value in ids]
            )

    def pending(self, account: str) -> int:
        return self.db.execute(
            "SELECT COUNT(*) FROM inbox i JOIN mailbox m "
            "ON m.account=i.account AND m.epoch=i.epoch "
            "WHERE i.account=? AND i.notified=0",
            (account,),
        ).fetchone()[0]

    def feed(self, account: str, limit: int = 200) -> list[Card]:
        rows = self.db.execute(
            "SELECT i.* FROM inbox i JOIN mailbox m "
            "ON m.account=i.account AND m.epoch=i.epoch "
            "WHERE i.account=? ORDER BY i.id DESC LIMIT ?",
            (account, limit),
        ).fetchall()
        return [_card(row) for row in rows]

    def card(self, account: str, card_id: int) -> Card | None:
        row = self.db.execute(
            "SELECT * FROM inbox WHERE account=? AND id=?", (account, card_id)
        ).fetchone()
        return _card(row) if row is not None else None

    def mark_read(self, account: str, card_id: int) -> None:
        with self.db:
            self.db.execute(
                "UPDATE inbox SET unread=0 WHERE account=? AND id=?", (account, card_id)
            )

    def mark_unread(self, account: str, card_id: int) -> None:
        with self.db:
            self.db.execute(
                "UPDATE inbox SET unread=1 WHERE account=? AND id=?", (account, card_id)
            )

    def mark_all_read(self, account: str) -> None:
        with self.db:
            self.db.execute(
                "UPDATE inbox SET unread=0 WHERE account=? AND epoch="
                "(SELECT epoch FROM mailbox WHERE account=?)",
                (account, account),
            )

    def unread(self, account: str) -> int:
        return self.db.execute(
            "SELECT COUNT(*) FROM inbox i JOIN mailbox m "
            "ON m.account=i.account AND m.epoch=i.epoch "
            "WHERE i.account=? AND i.unread=1",
            (account,),
        ).fetchone()[0]

    def paused(self, account: str) -> bool:
        state = self.state(account)
        return bool(state and state["paused"])

    def pause(self, account: str, value: bool) -> bool:
        if self.state(account) is None:
            return False
        with self.db:
            self.db.execute("UPDATE mailbox SET paused=? WHERE account=?", (int(value), account))
        return True

    def prune(self, account: str, keep: int = 2000) -> None:
        # Undelivered cards are never pruned.
        with self.db:
            self.db.execute(
                "DELETE FROM inbox WHERE account=? AND notified=1 AND id NOT IN "
                "(SELECT id FROM inbox WHERE account=? ORDER BY id DESC LIMIT ?)",
                (account, account, keep),
            )
