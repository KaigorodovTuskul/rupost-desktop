"""Explicit configuration from a local JSON file; no environment or dotenv discovery."""

import hashlib
import json
import math
import os
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

SOUNDS = ("mail", "default", "silent")
APP_NAME = "RuPost"


class ConfigError(ValueError):
    """A safe error containing setting names, never supplied values."""


def default_root() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / "AppData" / "Local") / "RuPostNotifier"


def _text(data: dict[str, Any], key: str, default: str | None = None) -> str | None:
    value = data.get(key, default)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(f"Настройка {key} должна быть строкой")
    return value.strip() or None


def _number(data: dict[str, Any], key: str, default: float, maximum: float) -> float:
    raw = data.get(key, default)
    if isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        raise ConfigError(f"Настройка {key} должна быть числом")
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"Настройка {key} должна быть числом") from None
    if not math.isfinite(value) or not 0 < value <= maximum:
        raise ConfigError(f"Настройка {key} вне допустимого диапазона")
    return value


def _flag(data: dict[str, Any], key: str, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ConfigError(f"Настройка {key} должна быть true или false")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    imap_server: str
    email_user: str
    email_pass: str = field(default="", repr=False)
    imap_port: int = 993
    imap_folder: str = "INBOX"
    ca_file: str | None = None
    use_idle: bool = True
    poll_interval: float = 90.0
    idle_renew: float = 45.0
    socket_timeout: float = 20.0
    hide_subject: bool = False
    web_url: str | None = None
    sound: str = "mail"
    quiet_from: int | None = None
    quiet_to: int | None = None
    run_at_logon: bool = True
    data_path: Path = field(default_factory=lambda: default_root() / "state.sqlite3")
    log_path: Path = field(default_factory=lambda: default_root() / "app.log")

    @property
    def account_key(self) -> str:
        # Namespace local state by mailbox only; never by password.
        parts = (self.imap_server, str(self.imap_port), self.email_user, self.imap_folder)
        return hashlib.sha256("\0".join(parts).encode()).hexdigest()

    def with_password(self, password: str) -> "Settings":
        return replace(self, email_pass=password)

    def to_mapping(self) -> dict[str, Any]:
        """Persistable settings without the password and without absolute logs."""
        data = {
            "imap_server": self.imap_server,
            "email_user": self.email_user,
            "imap_port": self.imap_port,
            "imap_folder": self.imap_folder,
            "use_idle": self.use_idle,
            "hide_subject": self.hide_subject,
            "sound": self.sound,
            "run_at_logon": self.run_at_logon,
        }
        if self.ca_file:
            data["ca_file"] = self.ca_file
        if self.web_url:
            data["web_url"] = self.web_url
        if self.quiet_from is not None and self.quiet_to is not None:
            data["quiet_from"] = self.quiet_from
            data["quiet_to"] = self.quiet_to
        return data

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> "Settings":
        if not isinstance(data, dict):
            raise ConfigError("Файл настроек должен содержать объект JSON")
        server = _text(data, "imap_server")
        if not server:
            raise ConfigError("Не задана настройка imap_server")
        user = _text(data, "email_user")
        if not user:
            raise ConfigError("Не задана настройка email_user")
        sound = _text(data, "sound", "mail")
        if sound not in SOUNDS:
            raise ConfigError("Настройка sound: mail, default или silent")
        web_url = _text(data, "web_url")
        if web_url is not None and not web_url.lower().startswith(("http://", "https://")):
            raise ConfigError("Настройка web_url должна начинаться с https:// или http://")
        folder = _text(data, "imap_folder", "INBOX")
        if not folder:
            raise ConfigError("imap_folder не может быть пустой")
        root = default_root()
        quiet: dict[str, int] = {}
        if data.get("quiet_from") is not None or data.get("quiet_to") is not None:
            for key in ("quiet_from", "quiet_to"):
                raw = data.get(key)
                if raw is None:
                    raise ConfigError(f"Задайте {key} вместе с диапазоном тихих часов")
                if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= 23:
                    raise ConfigError(f"Настройка {key} должна быть часом от 0 до 23")
                quiet[key] = raw
        return cls(
            imap_server=server,
            email_user=user,
            imap_port=int(_number(data, "imap_port", 993, 65535)),
            imap_folder=folder,
            ca_file=_text(data, "ca_file"),
            use_idle=_flag(data, "use_idle", True),
            poll_interval=_number(data, "poll_interval", 90, 86400),
            idle_renew=_number(data, "idle_renew", 45, 1740),
            socket_timeout=_number(data, "socket_timeout", 20, 120),
            hide_subject=_flag(data, "hide_subject", False),
            web_url=web_url,
            sound=sound,
            quiet_from=quiet.get("quiet_from"),
            quiet_to=quiet.get("quiet_to"),
            run_at_logon=_flag(data, "run_at_logon", True),
            data_path=root / "state.sqlite3",
            log_path=root / "app.log",
        )

    @classmethod
    def load(cls, path: Path) -> "Settings":
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            raise ConfigError("Не удалось прочитать файл настроек") from None
        try:
            data = json.loads(raw)
        except ValueError:
            raise ConfigError("Файл настроек содержит некорректный JSON") from None
        return cls.from_mapping(data)
