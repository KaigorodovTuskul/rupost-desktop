"""All test data are synthetic. Block external sockets and real dotenv reads."""

import builtins
import io
import ipaddress
import os
import socket
from dataclasses import replace
from pathlib import Path

import pytest

from rupost_core.config import Settings
from rupost_core.storage import Store

SYNTHETIC = {
    "imap_server": "imap.example.invalid",
    "email_user": "test@example.invalid",
}
PASSWORD = "synthetic-password-for-tests"


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    # Do not inherit live credentials or state paths from the invoking shell.
    for key in ("EMAIL_PASS", "UV_ENV_FILE", "LOCALAPPDATA", "IMAP_CA_FILE"):
        monkeypatch.delenv(key, raising=False)

    def guard_open(original):
        def guarded(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)):
                path = Path(os.fsdecode(file))
                if path.name == ".env" or path.name.startswith(".env."):
                    raise AssertionError("Tests must not open dotenv files")
            return original(file, *args, **kwargs)

        return guarded

    monkeypatch.setattr(builtins, "open", guard_open(builtins.open))
    monkeypatch.setattr(io, "open", guard_open(io.open))
    monkeypatch.setattr(os, "open", guard_open(os.open))

    def loopback(host):
        if isinstance(host, bytes):
            host = host.decode()
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return host == "localhost"

    original_connect = socket.socket.connect
    original_lookup = socket.getaddrinfo

    def connect(sock, address):
        if isinstance(address, tuple) and not loopback(address[0]):
            raise AssertionError("External network is forbidden in tests")
        return original_connect(sock, address)

    def lookup(host, *args, **kwargs):
        if host is not None and not loopback(host):
            raise AssertionError("External DNS is forbidden in tests")
        return original_lookup(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", lookup)


@pytest.fixture
def settings(tmp_path):
    base = Settings.from_mapping({**SYNTHETIC, "sound": "silent"})
    return replace(
        base, data_path=tmp_path / "state.sqlite3", log_path=tmp_path / "app.log"
    ).with_password(PASSWORD)


@pytest.fixture
def store(settings):
    value = Store(settings.data_path)
    yield value
    value.close()
