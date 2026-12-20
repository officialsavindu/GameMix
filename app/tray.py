"""System tray icon and menu."""
from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from app import theme
from app.icons import app_icon
from app.window import MainWindow
from core.controller import AppState, GameMixController
from models.audio_state import AudioMode


class Tray(QSystemTrayIcon):
    def __init__(self, controller: GameMixController, window: MainWindow) -> None:
        self._icons = {mode: app_icon(None if mode is AudioMode.NORMAL else theme.MODE_COLORS[mode])
                       for mode in AudioMode}
        super().__init__(self._icons[AudioMode.NORMAL])
        self.c, self.w = controller, window
        self._mode = AudioMode.NORMAL
        self._told_minimized = False
        menu = QMenu()
        self.a_open = QAction("Open GameMix", menu)
        self.a_mute = QAction("Mute Spotify", menu, checkable=True)
        self.a_boost = QAction("Boost music", menu, checkable=True)
        self.a_reset = QAction("Restore normal volume", menu)
        self.a_play = QAction("Pause / resume Spotify", menu)
        self.a_exit = QAction("Exit GameMix", menu)
        self.a_open.triggered.connect(window.bring_to_front)
        self.a_mute.triggered.connect(lambda: controller.toggle_mute())
        self.a_boost.triggered.connect(lambda: controller.toggle_boost())
        self.a_reset.triggered.connect(lambda: controller.reset())
        self.a_play.triggered.connect(lambda: controller.play_pause())
        self.a_exit.triggered.connect(window.request_quit)
        menu.addAction(self.a_open)
        menu.addSeparator()
        for a in (self.a_mute, self.a_boost, self.a_reset, self.a_play):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(self.a_exit)
        menu.setStyleSheet(theme.STYLESHEET)
        self._menu = menu
        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)
        window.state_polled.connect(self.update_state)

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.w.toggle_visibility()

    def update_state(self, s: AppState) -> None:
        if s.mode != self._mode:
            self._mode = s.mode
            self.setIcon(self._icons[s.mode])
        vol = f"{round(s.spotify_volume * 100)}%" if s.spotify_volume is not None else "Spotify not found"
        self.setToolTip(f"GameMix — {s.mode.value} · {vol}\nProfile: {s.profile_name}")
        self.a_mute.setChecked(s.manual_mute)
        self.a_boost.setChecked(s.manual_boost)

    def notify_minimized(self) -> None:
        if not self._told_minimized and self.supportsMessages():
            self._told_minimized = True
            self.showMessage("GameMix is still running",
                             "Music control keeps working in the background. Right-click the tray icon to exit.",
                             app_icon(), 4000)
