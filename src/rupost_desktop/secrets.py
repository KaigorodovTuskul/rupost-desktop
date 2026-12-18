"""Mailbox password storage in the Windows Credential Locker.

The password is never written to the config file: Windows keeps it encrypted with
DPAPI under the current user account and shows it in Credential Manager, where the
user can revoke it without touching any file.
"""

import logging

from rupost_core.config import Settings

SERVICE = "RuPostNotifier"

log = logging.getLogger(__name__)


class SecretError(Exception):
    """The credential store is unavailable; the app cannot authenticate."""


def key_for(server: str, user: str) -> str:
    return f"{user}@{server}"


def load(server: str, user: str) -> str:
    import keyring

    try:
        return keyring.get_password(SERVICE, key_for(server, user)) or ""
    except Exception as error:
        raise SecretError("Хранилище паролей Windows недоступно") from error


def save(server: str, user: str, password: str) -> None:
    import keyring

    try:
        keyring.set_password(SERVICE, key_for(server, user), password)
    except Exception as error:
        raise SecretError("Не удалось сохранить пароль в хранилище Windows") from error


def delete(server: str, user: str) -> None:
    import keyring

    try:
        keyring.delete_password(SERVICE, key_for(server, user))
    except Exception:
        log.info("No stored password to remove")
        return
    log.info("Stored password removed")


def from_vault(settings: Settings) -> Settings:
    return settings.with_password(load(settings.imap_server, settings.email_user))


def to_vault(settings: Settings) -> None:
    if settings.email_pass:
        save(settings.imap_server, settings.email_user, settings.email_pass)
