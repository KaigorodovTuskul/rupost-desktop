"""Settings form shared by the first-run wizard and later edits."""

import logging
import re
import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from rupost_core.config import ConfigError, Settings

log = logging.getLogger(__name__)

PAGES = ("Сервер", "Учётная запись", "Уведомления")
SOUNDS = (("Почтовый звук", "mail"), ("Обычный", "default"), ("Без звука", "silent"))
EMAIL = re.compile(r"[^\s@]+@[^\s@]+")


class SettingsDialog(QDialog):
    """Collects IMAP, credentials and notification preferences in three steps."""

    tested = Signal(bool, str)

    def __init__(self, current: Settings | None = None, first_run: bool = False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("RuPost: первая настройка" if first_run else "RuPost: настройки")
        self.setModal(True)
        self.setMinimumWidth(480)
        self.first_run = first_run
        self._result: Settings | None = None
        self._build()
        self._load(current)
        self.tested.connect(self._show_test)

    # --- layout -----------------------------------------------------------
    def _build(self) -> None:
        self.heading = QLabel()
        self.stack = QStackedWidget()
        self.stack.addWidget(self._server_page())
        self.stack.addWidget(self._account_page())
        self.stack.addWidget(self._notify_page())
        self.buttons = QDialogButtonBox()
        self.back = self.buttons.addButton("Назад", QDialogButtonBox.ActionRole)
        self.next = self.buttons.addButton("Далее", QDialogButtonBox.ActionRole)
        self.finish = self.buttons.addButton("Готово", QDialogButtonBox.AcceptRole)
        self.buttons.rejected.connect(self.reject)
        self.back.clicked.connect(self._back)
        self.next.clicked.connect(self._next)
        self.finish.clicked.connect(self._accept)
        layout = QVBoxLayout(self)
        layout.addWidget(self.heading)
        layout.addWidget(self.stack)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addWidget(self.buttons)
        self.stack.currentChanged.connect(self._sync_buttons)
        self._sync_buttons()

    def _server_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.server = QLineEdit()
        self.server.setPlaceholderText("imap.example.invalid")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(993)
        self.folder = QLineEdit("INBOX")
        form.addRow("IMAP-сервер", self.server)
        form.addRow("Порт", self.port)
        form.addRow("Папка", self.folder)
        return page

    def _account_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.user = QLineEdit()
        self.user.setPlaceholderText("user@example.invalid")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.reveal = QCheckBox("Показать")
        self.reveal.toggled.connect(self._toggle_reveal)
        row = QHBoxLayout()
        row.addWidget(self.password)
        row.addWidget(self.reveal)
        self.test_button = QPushButton("Проверить вход")
        self.test_button.clicked.connect(self._start_test)
        self.test_result = QLabel()
        self.test_result.setWordWrap(True)
        form.addRow("Адрес почты", self.user)
        form.addRow("Пароль", row)
        form.addRow("", self.test_button)
        form.addRow("", self.test_result)
        return page

    def _notify_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.web_url = QLineEdit()
        self.web_url.setPlaceholderText("https://mail.example.invalid/")
        self.sound = QComboBox()
        for label, value in SOUNDS:
            self.sound.addItem(label, value)
        self.hide_subject = QCheckBox("Скрывать тему в уведомлении")
        self.hide_subject.setToolTip(
            "Отправитель останется видимым. Включайте, если тему видно на экране блокировки."
        )
        form.addRow("Веб-клиент", self.web_url)
        form.addRow("Звук", self.sound)
        form.addRow("", self.hide_subject)
        note = QLabel("Пароль хранится в диспетчере учётных данных Windows, а не в файле.")
        note.setWordWrap(True)
        note.setEnabled(False)
        form.addRow("", note)
        return page

    # --- data -------------------------------------------------------------
    def _load(self, current: Settings | None) -> None:
        if current is not None:
            self.server.setText(current.imap_server)
            self.port.setValue(current.imap_port)
            self.folder.setText(current.imap_folder)
            self.user.setText(current.email_user)
            self.password.setText(current.email_pass)
            self.web_url.setText(current.web_url or "")
            index = self.sound.findData(current.sound)
            if index >= 0:
                self.sound.setCurrentIndex(index)
            self.hide_subject.setChecked(current.hide_subject)
        self.stack.setCurrentIndex(0)
        self._clear()
        self._sync_buttons()

    def collect(self) -> Settings | None:
        """Build settings from the fields, or show a message and return None."""
        try:
            settings = Settings.from_mapping(
                {
                    "imap_server": self.server.text().strip(),
                    "imap_port": self.port.value(),
                    "imap_folder": self.folder.text().strip(),
                    "email_user": self.user.text().strip(),
                    "web_url": self.web_url.text().strip() or None,
                    "sound": self.sound.currentData(),
                    "hide_subject": self.hide_subject.isChecked(),
                }
            )
        except ConfigError as error:
            self._warn(str(error))
            return None
        if not EMAIL.fullmatch(settings.email_user):
            self._warn("Адрес почты должен быть вида user@example.invalid")
            return None
        return settings.with_password(self.password.text())

    def result_settings(self) -> Settings | None:
        return self._result

    # --- behaviour --------------------------------------------------------
    def _toggle_reveal(self, shown: bool) -> None:
        self.password.setEchoMode(QLineEdit.Normal if shown else QLineEdit.Password)

    def _sync_buttons(self) -> None:
        index = self.stack.currentIndex()
        last = index == self.stack.count() - 1
        self.heading.setText(f"{index + 1}/{self.stack.count()} · {PAGES[index]}")
        self.back.setEnabled(index > 0)
        self.next.setVisible(not last)
        self.finish.setVisible(last)

    def _back(self) -> None:
        self._clear()
        self.stack.setCurrentIndex(max(0, self.stack.currentIndex() - 1))

    def _warn(self, text: str) -> bool:
        self.message.setText(text)
        self.message.setStyleSheet("color: #b3261e;")
        return False

    def _clear(self) -> None:
        self.message.setText("")

    def _validate_page(self, index: int) -> bool:
        """Only the fields of the current page: the rest is not filled in yet."""
        if index == 0:
            server = self.server.text().strip()
            if not server:
                return self._warn("Укажите адрес IMAP-сервера.")
            if any(character.isspace() for character in server):
                return self._warn("В адресе сервера не должно быть пробелов.")
            if not self.folder.text().strip():
                return self._warn("Укажите папку, например INBOX.")
            return True
        if index == 1:
            if not EMAIL.fullmatch(self.user.text().strip()):
                return self._warn("Адрес почты должен быть вида user@example.invalid")
            if not self.password.text():
                return self._warn("Введите пароль: без него вход невозможен.")
            return True
        return self.collect() is not None

    def _next(self) -> None:
        if not self._validate_page(self.stack.currentIndex()):
            return
        self._clear()
        self.stack.setCurrentIndex(min(self.stack.count() - 1, self.stack.currentIndex() + 1))

    def _accept(self) -> None:
        for index in range(self.stack.count()):
            if not self._validate_page(index):
                self.stack.setCurrentIndex(index)
                return
        settings = self.collect()
        if settings is None:
            return
        self._clear()
        self._result = settings
        self.accept()

    def _start_test(self) -> None:
        settings = self.collect()
        if settings is None:
            return
        if not settings.email_pass:
            self.test_result.setText("Введите пароль, чтобы проверить вход.")
            return
        self.test_button.setEnabled(False)
        self.test_result.setText("Проверяю…")
        threading.Thread(target=self._test_worker, args=(settings,), daemon=True).start()

    def _test_worker(self, settings: Settings) -> None:
        # Own thread: a blocked IMAP login must never freeze the dialog.
        from rupost_core.mail import MailAuthError, MailReader

        reader = MailReader(settings)
        try:
            reader.connect()
            reader.snapshot()
        except MailAuthError:
            self.tested.emit(False, "Сервер отклонил адрес или пароль.")
        except Exception as error:
            self.tested.emit(False, f"Подключиться не удалось ({type(error).__name__}).")
        else:
            mode = "IDLE поддерживается" if reader.can_idle else "IDLE нет, будет опрос"
            self.tested.emit(True, f"Вход выполнен; {mode}.")
        finally:
            reader.close()

    def _show_test(self, ok: bool, text: str) -> None:
        self.test_result.setText(text)
        self.test_result.setStyleSheet("color: #1b7f3a;" if ok else "color: #b3261e;")
        self.test_button.setEnabled(True)
