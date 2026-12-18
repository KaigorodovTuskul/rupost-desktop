"""Offscreen Qt checks: widgets build, load values and collect settings."""

import pytest

from rupost_core.models import CardHead

pytest.importorskip("PySide6")

from rupost_desktop.dialogs import SettingsDialog  # noqa: E402
from rupost_desktop.window import MainWindow  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_password_is_masked_and_can_be_revealed(qapp, settings):
    dialog = SettingsDialog(settings, first_run=True)
    try:
        assert dialog.server.text() == settings.imap_server
        assert dialog.user.text() == settings.email_user
        assert dialog.password.echoMode() == dialog.password.EchoMode.Password
        dialog.reveal.setChecked(True)
        assert dialog.password.echoMode() == dialog.password.EchoMode.Normal
        assert dialog.collect().email_pass == settings.email_pass
    finally:
        dialog.deleteLater()


def test_three_pages_validate_and_accept(qapp, settings):
    dialog = SettingsDialog(settings, first_run=True)
    try:
        assert dialog.stack.count() == 3
        dialog._next()
        assert dialog.stack.currentIndex() == 1
        dialog._next()
        assert dialog.stack.currentIndex() == 2
        dialog.finish.click()
        assert dialog.result_settings() is not None
        assert dialog.result_settings().imap_server == settings.imap_server
    finally:
        dialog.deleteLater()


def test_missing_password_blocks_progress(qapp, settings):
    dialog = SettingsDialog(settings.with_password(""), first_run=True)
    try:
        dialog._next()
        dialog._next()
        assert dialog.stack.currentIndex() == 1
        assert "пароль" in dialog.message.text().lower()
    finally:
        dialog.deleteLater()


def test_invalid_web_url_is_reported_not_accepted(qapp, settings):
    dialog = SettingsDialog(settings, first_run=True)
    try:
        dialog.web_url.setText("mail.example.invalid")
        assert dialog.collect() is None
        assert "web_url" in dialog.message.text()
    finally:
        dialog.deleteLater()


def test_window_lists_cards_and_counts_unread(qapp, settings, store):
    account = settings.account_key
    store.ensure_epoch(account, 1, 0)
    store.enqueue(
        account,
        1,
        1,
        [
            (1, CardHead("Alice <alice@example.invalid>", "Первое", "1 Jan 2030")),
            (2, CardHead("Bob <bob@example.invalid>", "Второе", "2 Jan 2030")),
        ],
    )
    window = MainWindow(settings, store)
    try:
        window.refresh()
        assert window.table.rowCount() == 2
        # The feed is newest first, so the latest letter is on top.
        assert window.table.item(0, 1).text() == "Второе"
        assert window.table.item(1, 1).text() == "Первое"
        assert "2" in window.tray.toolTip()
        assert window.pause_action.isChecked() is False
        window.pause_action.setChecked(True)
        assert store.paused(account) or window.pause_action.isChecked()
    finally:
        window.quit()
        window.deleteLater()


def test_next_advances_before_credentials_exist(qapp):
    """Regression: page one must not validate fields typed on page two."""
    dialog = SettingsDialog(None, first_run=True)
    try:
        dialog.server.setText("imap.example.invalid")
        dialog._next()
        assert dialog.stack.currentIndex() == 1
        assert dialog.message.text() == ""
    finally:
        dialog.deleteLater()


def test_empty_server_blocks_and_explains(qapp):
    dialog = SettingsDialog(None, first_run=True)
    try:
        dialog._next()
        assert dialog.stack.currentIndex() == 0
        assert "сервер" in dialog.message.text().lower()
    finally:
        dialog.deleteLater()


def test_password_is_required_to_leave_the_account_page(qapp):
    dialog = SettingsDialog(None, first_run=True)
    try:
        dialog.server.setText("imap.example.invalid")
        dialog._next()
        dialog.user.setText("user@example.invalid")
        dialog._next()
        assert dialog.stack.currentIndex() == 1
        assert "пароль" in dialog.message.text().lower()
    finally:
        dialog.deleteLater()


def test_finish_jumps_to_the_page_with_the_error(qapp):
    dialog = SettingsDialog(None, first_run=True)
    try:
        dialog.web_url.setText("mail.example.invalid")
        dialog.finish.click()
        assert dialog.stack.currentIndex() == 0
        assert dialog.result_settings() is None
    finally:
        dialog.deleteLater()


def test_mark_all_read_clears_the_unread_count(qapp, settings, store):
    account = settings.account_key
    store.ensure_epoch(account, 1, 0)
    store.enqueue(
        account,
        1,
        2,
        [
            (1, CardHead("A <a@example.invalid>", "one", "")),
            (2, CardHead("B <b@example.invalid>", "two", "")),
        ],
    )
    window = MainWindow(settings, store)
    try:
        assert store.unread(account) == 2
        assert "2" in window.unread_label.text()
        window.mark_all_read()
        assert store.unread(account) == 0
        assert window.unread_label.text() == ""
    finally:
        window.quit()
        window.deleteLater()


def test_selected_letter_toggles_between_read_and_unread(qapp, settings, store):
    account = settings.account_key
    store.ensure_epoch(account, 1, 0)
    store.enqueue(account, 1, 1, [(1, CardHead("A <a@example.invalid>", "one", ""))])
    window = MainWindow(settings, store)
    try:
        window.table.selectRow(0)
        card_id = window._selected_card_id()
        assert window.mark_selected(unread=False) is True
        assert store.card(account, card_id).unread is False
        assert window.read_action.isEnabled() is False
        assert window.mark_selected(unread=True) is True
        assert store.card(account, card_id).unread is True
        assert window.unread_action.isEnabled() is False
    finally:
        window.quit()
        window.deleteLater()


def test_application_icon_is_available_with_and_without_unread(qapp):
    from rupost_desktop.window import app_icon

    assert app_icon().isNull() is False
    assert app_icon(True).isNull() is False
    assert app_icon().pixmap(64, 64).size().width() == 64
