"""Read and write the per-user config file; the password lives in the locker."""

import json
import logging
import os
import tempfile
from pathlib import Path

from rupost_core.config import Settings, default_root

from . import secrets

log = logging.getLogger(__name__)

CONFIG_NAME = "config.json"


def default_config_path() -> Path:
    return default_root() / CONFIG_NAME


def load(path: Path) -> Settings:
    """Settings plus the password from the Credential Locker, if it is stored."""
    settings = Settings.load(path)
    try:
        return secrets.from_vault(settings)
    except secrets.SecretError as error:
        # Without a password the app can still show settings and ask for one.
        log.warning("Credential locker unavailable (%s)", type(error).__name__)
        return settings


def save(path: Path, settings: Settings) -> None:
    """Write settings atomically; the password goes to the locker, not to the file."""
    secrets.to_vault(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(settings.to_mapping(), ensure_ascii=False, indent=2) + "\n"
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".config-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
