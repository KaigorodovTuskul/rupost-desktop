import pytest

from rupost_desktop import secrets


def test_password_round_trip_stays_in_the_vault(vault):
    secrets.save("imap.example.invalid", "user@example.invalid", "synthetic-secret")
    assert vault == {
        ("RuPostNotifier", "user@example.invalid@imap.example.invalid"): "synthetic-secret"
    }
    assert secrets.load("imap.example.invalid", "user@example.invalid") == "synthetic-secret"
    secrets.delete("imap.example.invalid", "user@example.invalid")
    assert secrets.load("imap.example.invalid", "user@example.invalid") == ""


def test_delete_is_idempotent(vault):
    secrets.delete("imap.example.invalid", "user@example.invalid")
    assert vault == {}


def test_unavailable_vault_is_reported_not_raised_from_the_app(monkeypatch):
    import keyring

    def broken(*args, **kwargs):
        raise OSError("vault locked")

    monkeypatch.setattr(keyring, "get_password", broken)
    with pytest.raises(secrets.SecretError):
        secrets.load("imap.example.invalid", "user@example.invalid")
