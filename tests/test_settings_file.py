import json
from pathlib import Path

from rupost_core.config import Settings
from rupost_desktop import settings_file

SYNTHETIC = {
    "imap_server": "imap.example.invalid",
    "email_user": "user@example.invalid",
    "web_url": "https://mail.example.invalid/",
}


def test_password_never_reaches_the_file(vault, tmp_path):
    path = tmp_path / "config.json"
    settings = Settings.from_mapping(SYNTHETIC).with_password("synthetic-secret")
    settings_file.save(path, settings)

    written = path.read_text(encoding="utf-8")
    assert "synthetic-secret" not in written
    data = json.loads(written)
    assert data["imap_server"] == "imap.example.invalid"
    assert "email_pass" not in data
    assert vault, "password must be stored in the credential locker"


def test_round_trip_restores_the_password_from_the_vault(vault, tmp_path):
    path = tmp_path / "config.json"
    original = Settings.from_mapping(SYNTHETIC).with_password("synthetic-secret")
    settings_file.save(path, original)
    restored = settings_file.load(path)
    assert restored.email_pass == "synthetic-secret"
    assert restored.web_url == original.web_url


def test_save_is_atomic_and_leaves_no_temporary_files(vault, tmp_path):
    path = tmp_path / "config.json"
    settings = Settings.from_mapping(SYNTHETIC).with_password("synthetic-secret")
    settings_file.save(path, settings)
    settings_file.save(path, settings)
    assert [entry.name for entry in tmp_path.iterdir()] == ["config.json"]


def test_missing_password_does_not_block_settings(vault, tmp_path):
    path = tmp_path / "config.json"
    Path(path).write_text(json.dumps(SYNTHETIC), encoding="utf-8")
    assert settings_file.load(path).email_pass == ""
