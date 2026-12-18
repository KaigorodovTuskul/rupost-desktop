from dataclasses import replace
from datetime import datetime

import pytest

from rupost_core.config import ConfigError, Settings
from rupost_core.notifier import in_quiet_hours

SYNTHETIC = {"imap_server": "imap.example.invalid", "email_user": "user@example.invalid"}


def test_defaults_are_safe_and_password_never_persists():
    settings = Settings.from_mapping(SYNTHETIC).with_password("private-value")
    assert settings.imap_port == 993
    assert settings.hide_subject is False
    assert settings.idle_renew == 45
    assert settings.sound == "mail"
    assert "private-value" not in repr(settings)
    assert "email_pass" not in settings.to_mapping()
    assert Settings.from_mapping(settings.to_mapping()).imap_server == settings.imap_server


def test_account_key_ignores_password_and_follows_the_mailbox():
    base = Settings.from_mapping(SYNTHETIC)
    assert base.account_key == base.with_password("another").account_key
    assert base.account_key != replace(base, imap_folder="Archive").account_key
    assert base.account_key != replace(base, imap_server="imap.other.invalid").account_key


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({}, "imap_server"),
        ({"imap_server": "h"}, "email_user"),
        ({**SYNTHETIC, "imap_port": 0}, "imap_port"),
        ({**SYNTHETIC, "imap_port": "порт"}, "imap_port"),
        ({**SYNTHETIC, "imap_port": True}, "imap_port"),
        ({**SYNTHETIC, "sound": "loud"}, "sound"),
        ({**SYNTHETIC, "hide_subject": "yes"}, "hide_subject"),
        ({**SYNTHETIC, "imap_folder": "  "}, "imap_folder"),
        ({**SYNTHETIC, "quiet_from": 24, "quiet_to": 6}, "quiet_from"),
        ({**SYNTHETIC, "quiet_from": 20}, "quiet_to"),
    ],
)
def test_invalid_configuration_names_the_setting(payload, message):
    with pytest.raises(ConfigError) as error:
        Settings.from_mapping(payload)
    assert message in str(error.value)


def test_web_url_is_optional_and_must_be_http():
    assert Settings.from_mapping(SYNTHETIC).web_url is None
    linked = Settings.from_mapping({**SYNTHETIC, "web_url": "https://mail.example.invalid/"})
    assert linked.to_mapping()["web_url"] == "https://mail.example.invalid/"
    with pytest.raises(ConfigError) as error:
        Settings.from_mapping({**SYNTHETIC, "web_url": "mail.example.invalid"})
    assert "web_url" in str(error.value)


def test_quiet_hours_wrap_midnight_and_are_optional():
    night = Settings.from_mapping({**SYNTHETIC, "quiet_from": 20, "quiet_to": 9})
    assert in_quiet_hours(night, datetime(2030, 1, 1, 23, 0))
    assert in_quiet_hours(night, datetime(2030, 1, 1, 8, 59))
    assert not in_quiet_hours(night, datetime(2030, 1, 1, 9, 0))
    assert not in_quiet_hours(night, datetime(2030, 1, 1, 12, 0))

    day = Settings.from_mapping({**SYNTHETIC, "quiet_from": 9, "quiet_to": 18})
    assert in_quiet_hours(day, datetime(2030, 1, 1, 12, 0))
    assert not in_quiet_hours(day, datetime(2030, 1, 1, 8, 0))

    assert not in_quiet_hours(Settings.from_mapping(SYNTHETIC))
