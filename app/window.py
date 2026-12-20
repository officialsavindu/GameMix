"""Main window: sidebar navigation + pages."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QMainWindow,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from app.dashboard import DashboardPage
from app.icons import app_icon, paint_logo
from app.profiles_page import ProfilesPage
from app.settings import SettingsPage
from app.widgets import label
from core.controller import GameMixController

APP_VERSION = "1.0.0"


class MainWindow(QMainWindow):
    quit_requested = Signal()
    state_polled = Signal(object)

    def __init__(self, controller: GameMixController) -> None:
        super().__init__()
        self.c = controller
        self.tray_available = False
        self._really_quit = False
        self.setWindowTitle("GameMix")
        self.setWindowIcon(app_icon())
        self.resize(1180, 780)
        self.setMinimumSize(1020, 700)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Sidebar
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(224)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 22, 16, 18)
        sl.setSpacing(6)
        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(paint_logo(36))
        brand.addWidget(logo)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("GameMix", "AppName"))
        names.addWidget(label("Gaming audio controller", "AppTag"))
        brand.addLayout(names, 1)
        sl.addLayout(brand)
        sl.addSpacing(26)

        self.stack = QStackedWidget()
        self.dashboard = DashboardPage(controller)
        self.profiles = ProfilesPage(controller)
        self.settings = SettingsPage(controller)
        self.group = QButtonGroup(self)
        for i, (title, page) in enumerate((("Dashboard", self.dashboard), ("Profiles", self.profiles),
                                           ("Settings", self.settings))):
            btn = QPushButton(title)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(btn, i)
            sl.addWidget(btn)
            self.stack.addWidget(page)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.go_to)
        sl.addStretch(1)
        sl.addWidget(label("Only Spotify's volume is changed. Discord audio is analysed locally and never stored.",
                           "SidebarFooter", wrap=True))
        sl.addSpacing(6)
        sl.addWidget(label(f"v{APP_VERSION}", "SidebarFooter"))
        layout.addWidget(side)
        layout.addWidget(self.stack, 1)

        controller.profiles.add_listener(lambda: QTimer.singleShot(0, self.profiles.reload))

        self._timer = QTimer(self)
        self._timer.setInterval(50)  # 20 fps UI refresh from controller snapshot
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        self._poll()

    def go_to(self, index: int) -> None:
        if index == self.stack.currentIndex():
            return
        if index == 2:
            self.settings.load()
        self.stack.setCurrentIndex(index)
        self.group.button(index).setChecked(True)
        page = self.stack.currentWidget()
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", page)
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _poll(self) -> None:
        state = self.c.state()
        if self.isVisible() and self.stack.currentIndex() == 0:
            self.dashboard.refresh(state)
        self.state_polled.emit(state)

    def toggle_visibility(self) -> None:
        if self.isVisible() and self.isActiveWindow():
            self.hide()
        else:
            self.bring_to_front()

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def request_quit(self) -> None:
        self._really_quit = True
        self.quit_requested.emit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._really_quit and self.tray_available and self.c.settings.get().minimize_to_tray:
            event.ignore()
            self.hide()
            return
        event.accept()
        self.request_quit()
