"""The installer drives these flags; a shadowed parameter once inverted them."""


def test_register_flag_registers_and_unregister_flag_removes(monkeypatch):
    from rupost_desktop import __main__ as entry
    from rupost_desktop import toast

    calls = []
    monkeypatch.setattr(toast, "register", lambda: calls.append("register"))
    monkeypatch.setattr(toast, "unregister", lambda: calls.append("unregister"))

    assert entry.toggle_registration(False) == 0
    assert entry.toggle_registration(True) == 0
    assert calls == ["register", "unregister"]


def test_registration_failure_is_reported(monkeypatch):
    from rupost_desktop import __main__ as entry
    from rupost_desktop import toast

    def broken():
        raise OSError("registry denied")

    monkeypatch.setattr(toast, "register", broken)
    assert entry.toggle_registration(False) == 1
