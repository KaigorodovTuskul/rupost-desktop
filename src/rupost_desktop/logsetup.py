"""Logging that never writes credentials, mail contents or client library chatter."""

import logging
import re
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler

from rupost_core.config import Settings


class SafeFormatter(logging.Formatter):
    """Redact configured secrets if one ever reaches a log record."""

    def __init__(self, secrets: tuple[str, ...]):
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self.secrets = sorted((value for value in secrets if value), key=len, reverse=True)

    def formatTime(self, record, datefmt=None):
        return datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")

    def format(self, record):
        result = super().format(record)
        for secret in self.secrets:
            result = result.replace(secret, "<redacted>")
        return re.sub(r"\b[0-9]{5}:[A-Za-z0-9_-]{20,}\b", "<redacted-token>", result)


def configure_logging(settings: Settings) -> None:
    formatter = SafeFormatter((settings.email_pass, settings.email_user, settings.imap_server))
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    settings.log_path.parent.mkdir(parents=True, exist_ok=True)
    logfile = RotatingFileHandler(
        settings.log_path, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
    )
    logfile.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[console, logfile], force=True)
    library = logging.getLogger("imapclient")
    library.handlers = [logging.NullHandler()]
    library.propagate = False
