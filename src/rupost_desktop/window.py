"""Main window, letter feed and tray icon. Reads local state only."""

import logging
from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
)

from rupost_core.config import Settings
from rupost_core.models import Card
from rupost_core.storage import Store

from .resources import icon_path

log = logging.getLogger(__name__)

COLUMNS = ("От", "Тема", "Дата письма")
REFRESH_MS = 3000


def _fallback_icon() -> QIcon:
    """Used only if the bundled .ico is missing, so the app never looks broken."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#1f6feb"))
    painter.drawRoundedRect(2, 2, 60, 60, 14, 14)
    painter.end()
    return QIcon(pixmap)


def app_icon(unread: bool = False) -> QIcon:
    icon = QIcon(str(icon_path()))
    if icon.isNull():
        icon = _fallback_icon()
    if not unread:
        return icon
    pixmap = icon.pixmap(64, 64)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor("#ffffff"), 4))
    painter.setBrush(QColor("#e53935"))
    side = pixmap.width()
    painter.drawEllipse(side - 28, side - 28, 24, 24)
    painter.end()
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    settings_requested = Signal()
    quit_requested = Signal()
    pause_changed = Signal(bool)

    def __init__(self, settings: Settings, store: Store, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.store = store
        self.account = settings.account_key
        self.status_provider: Callable[[], str] | None = None
        self._warned_about_tray = False
        self.setWindowTitle("RuPost")
        self.setWindowIcon(app_icon())
        self.resize(820, 520)
        self._build()
        self._build_tray()
        self.refresh()
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    # --- layout -----------------------------------------------------------
    def _build(self) -> None:
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.itemSelectionChanged.connect(self._update_actions)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.cellDoubleClicked.connect(lambda row, _column: self._open_row(row))
        self.table.activated.connect(lambda index: self._open_row(index.row()))
        self.setCentralWidget(self.table)

        bar = QToolBar("Действия", self)
        bar.setIconSize(QSize(18, 18))
        bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(bar)
        self.open_action = QAction("Открыть в веб-клиенте", self)
        self.open_action.triggered.connect(self._open_selected)
        self.read_action = QAction("Прочитать", self)
        self.read_action.triggered.connect(lambda: self.mark_selected(unread=False))
        self.unread_action = QAction("Не прочитано", self)
        self.unread_action.triggered.connect(lambda: self.mark_selected(unread=True))
        self.read_all_action = QAction("Прочитать все", self)
        self.read_all_action.triggered.connect(self.mark_all_read)
        self.pause_action = QAction("Пауза", self)
        self.pause_action.setCheckable(True)
        self.pause_action.toggled.connect(self.pause_changed.emit)
        self.settings_action = QAction("Настройки", self)
        self.settings_action.triggered.connect(self.settings_requested.emit)
        for action in (
            self.open_action,
            self.read_action,
            self.read_all_action,
            self.pause_action,
            self.settings_action,
        ):
            bar.addAction(action)

        self.state_label = QLabel("Подключаюсь…")
        self.unread_label = QLabel()
        self.statusBar().addPermanentWidget(self.unread_label)
        self.statusBar().addPermanentWidget(self.state_label)

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("RuPost")
        menu = QMenu(self)
        activate = menu.addAction("Открыть окно")
        activate.triggered.connect(self._show_window)
        menu.addSeparator()
        menu.addAction(self.open_action)
        menu.addAction(self.read_action)
        menu.addAction(self.read_all_action)
        menu.addSeparator()
        menu.addAction(self.pause_action)
        menu.addAction(self.settings_action)
        menu.addSeparator()
        quit_action = menu.addAction("Выход")
        quit_action.triggered.connect(self.quit_requested.emit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    # --- data -------------------------------------------------------------
    def refresh(self) -> None:
        selected = self._selected_card_id()
        cards = self.store.feed(self.account, 200)
        self.table.setRowCount(len(cards))
        for row, card in enumerate(cards):
            self._fill_row(row, card)
        if selected is not None:
            self._select_card(selected)

        unread = self.store.unread(self.account)
        self.tray.setIcon(app_icon(bool(unread)))
        tip = f"RuPost: {unread} непрочитанных" if unread else "RuPost: нет новых писем"
        self.tray.setToolTip(tip)
        self.unread_label.setText(f"Непрочитанных: {unread}" if unread else "")
        paused = self.store.paused(self.account)
        self.pause_action.blockSignals(True)
        self.pause_action.setChecked(paused)
        self.pause_action.blockSignals(False)
        self.pause_action.setText("Уведомления на паузе" if paused else "Пауза")
        self.open_action.setEnabled(bool(cards))
        self.read_all_action.setEnabled(bool(unread))
        self._update_actions()

    def _fill_row(self, row: int, card: Card) -> None:
        sender = QTableWidgetItem(card.sender)
        sender.setData(Qt.UserRole, card.id)
        subject = QTableWidgetItem(card.subject)
        subject.setData(Qt.UserRole, card.id)
        if card.unread:
            for item in (sender, subject):
                font = item.font()
                font.setBold(True)
                item.setFont(font)
        self.table.setItem(row, 0, sender)
        self.table.setItem(row, 1, subject)
        self.table.setItem(row, 2, QTableWidgetItem(card.date))

    def _selected_card_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return None if item is None else item.data(Qt.UserRole)

    def _select_card(self, card_id: int) -> None:
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.data(Qt.UserRole) == card_id:
                self.table.selectRow(row)
                return

    def _update_actions(self) -> None:
        card_id = self._selected_card_id()
        card = self.store.card(self.account, card_id) if card_id is not None else None
        self.read_action.setEnabled(card is not None and card.unread)
        self.unread_action.setEnabled(card is not None and not card.unread)

    # --- actions ----------------------------------------------------------
    def _open_selected(self) -> None:
        card_id = self._selected_card_id()
        if card_id is not None:
            self.open_card(card_id)

    def _open_row(self, row: int) -> None:
        item = self.table.item(row, 0)
        if item is not None:
            self.open_card(item.data(Qt.UserRole))

    def open_card(self, card_id: int) -> None:
        url = self.settings.web_url
        if not url:
            self.set_state("Не задан адрес веб-клиента: откройте настройки.")
            return
        self.store.mark_read(self.account, card_id)
        if not QDesktopServices.openUrl(QUrl(url)):
            log.warning("Could not open the web client")
        self.refresh()

    def mark_selected(self, unread: bool) -> bool:
        card_id = self._selected_card_id()
        if card_id is None:
            return False
        if unread:
            self.store.mark_unread(self.account, card_id)
        else:
            self.store.mark_read(self.account, card_id)
        self.refresh()
        return True

    def mark_all_read(self) -> None:
        self.store.mark_all_read(self.account)
        self.refresh()

    def _context_menu(self, position) -> None:
        menu = QMenu(self)
        menu.addAction(self.open_action)
        menu.addSeparator()
        menu.addAction(self.read_action)
        menu.addAction(self.unread_action)
        menu.addSeparator()
        menu.addAction(self.read_all_action)
        menu.exec(self.table.viewport().mapToGlobal(position))

    def set_state(self, text: str) -> None:
        self.state_label.setText(text.splitlines()[0] if text else "")

    def _tick(self) -> None:
        self.refresh()
        if self.status_provider is not None:
            self.set_state(self.status_provider())

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._show_window()

    def _show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        event.ignore()
        self.hide()
        if not self._warned_about_tray:
            self._warned_about_tray = True
            self.tray.showMessage(
                "RuPost",
                "Приложение осталось в трее и продолжает слушать ящик.",
                QSystemTrayIcon.Information,
                5000,
            )

    def quit(self) -> None:
        self.timer.stop()
        self.tray.hide()
        self.close()
