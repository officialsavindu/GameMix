"""Settings page."""
from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QComboBox, QGridLayout, QHBoxLayout, QKeySequenceEdit, QMessageBox, QPushButton,
                               QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from app import theme
from app.widgets import Card, PercentSlider, SwitchRow, ToggleSwitch, label
from core.controller import GameMixController
from core.hotkey_manager import HotkeyError, find_conflicts, is_single_key, parse_hotkey
from core.profile_manager import ProfileError
from core.settings_store import DEFAULT_HOTKEYS, HOTKEY_LABELS
from core.vad import SENSITIVITY_LABELS


def _ms_spin(lo: int, hi: int, step: int) -> QSpinBox:
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setSingleStep(step)
    s.setSuffix(" ms")
    s.setFixedWidth(120)
    return s


class _FocusWatcher(QObject):
    """Releases global shortcuts while a shortcut box is being edited, so the
    key combo reaches the box instead of triggering GameMix."""

    def __init__(self, page: "SettingsPage") -> None:
        super().__init__(page)
        self.page = page

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.FocusIn:
            self.page.c.suspend_hotkeys()
        elif event.type() == QEvent.Type.FocusOut:
            QTimer.singleShot(0, self.page._resume_if_no_focus)
        return False


class SettingsPage(QWidget):
    def __init__(self, controller: GameMixController) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.c = controller
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        content = QWidget()
        content.setObjectName("Page")
        scroll.setWidget(content)
        root = QVBoxLayout(content)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(18)
        root.addWidget(label("Settings", "PageTitle"))
        root.addWidget(label("Changes apply when you press Save.", "PageSubtitle"))

        # Volumes (Default profile)
        vol = Card("Default volumes")
        row = QHBoxLayout()
        row.setSpacing(24)
        self.def_normal = PercentSlider("Spotify volume", "Used when no game profile is active")
        self.def_duck = PercentSlider("Discord ducking", "While a friend is speaking")
        self.def_boost = PercentSlider("Boost", "When boost is toggled on")
        for w in (self.def_normal, self.def_duck, self.def_boost):
            row.addWidget(w, 1)
        vol.body.addLayout(row)
        fade_row = QHBoxLayout()
        fcol = QVBoxLayout()
        fcol.addWidget(label("Fade duration", "ValueLarge"))
        fcol.addWidget(label("Smooth transition between volumes", "Hint"))
        fade_row.addLayout(fcol, 1)
        self.def_fade = _ms_spin(0, 5000, 50)
        fade_row.addWidget(self.def_fade)
        vol.body.addLayout(fade_row)
        root.addWidget(vol)

        # Voice detection
        vad = Card("Discord voice detection")
        self.sw_ducking = SwitchRow("Lower music when friends talk",
                                    "Listens only to Discord's own audio output, locally. Nothing is recorded or uploaded.")
        vad.body.addWidget(self.sw_ducking)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(10)
        self.sensitivity = QComboBox()
        self.sensitivity.addItems(SENSITIVITY_LABELS)
        self.sensitivity.setFixedWidth(160)
        self.attack = _ms_spin(40, 1000, 10)
        self.release = _ms_spin(200, 10000, 100)
        for r, (title, hint, w) in enumerate((
            ("Sensitivity", "Higher catches quieter voices; lower ignores more background noise", self.sensitivity),
            ("Speech detection delay", "Speech needed before music ducks (filters short sounds)", self.attack),
            ("Silence release delay", "Quiet time before music comes back", self.release),
        )):
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(title, "ValueLarge"))
            col.addWidget(label(hint, "Hint", wrap=True))
            grid.addLayout(col, r, 0)
            grid.addWidget(w, r, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.setColumnStretch(0, 1)
        vad.body.addLayout(grid)
        root.addWidget(vad)

        # Shortcuts
        keys = Card("Global shortcuts")
        keys.body.addWidget(label("Click a box and press a key or a combination. Single keys like M are allowed, "
                                  "and shortcuts work while a game or any other app is focused.", "Caption", wrap=True))
        self.notice = label(
            "<b>Single keys work everywhere, including while you type.</b> Pressing M in game chat or Discord "
            "also mutes your music (Shift+M, a capital M, doesn't trigger it).<br><br>"
            "<b>Pass-through</b> (default): the game still gets the key, so M may also open your in-game map.<br>"
            "<b>Block key</b>: GameMix swallows the key, so the game and every other app stop receiving it "
            "while GameMix is running.<br><br>"
            "Shortcuts are ignored while the GameMix window itself is focused. Games running as administrator "
            "can't be seen unless GameMix also runs as administrator.", "Notice", wrap=True)
        self.notice.setTextFormat(Qt.TextFormat.RichText)
        keys.body.addWidget(self.notice)
        kgrid = QGridLayout()
        kgrid.setHorizontalSpacing(14)
        kgrid.setVerticalSpacing(8)
        for col, text in ((0, "ACTION"), (1, "SHORTCUT"), (3, "BLOCK KEY"), (4, "STATUS")):
            kgrid.addWidget(label(text, "GridHead"), 0, col)
        self.key_edits: dict[str, QKeySequenceEdit] = {}
        self.key_block: dict[str, ToggleSwitch] = {}
        self.key_status: dict[str, object] = {}
        self._focus_watcher = _FocusWatcher(self)
        can_block = self.c.hotkeys_support_blocking
        for r, action in enumerate(DEFAULT_HOTKEYS, start=1):
            kgrid.addWidget(label(HOTKEY_LABELS[action], "RowLabel"), r, 0)
            edit = QKeySequenceEdit()
            if hasattr(edit, "setMaximumSequenceLength"):
                edit.setMaximumSequenceLength(1)
            edit.setFixedWidth(170)
            edit.installEventFilter(self._focus_watcher)
            edit.keySequenceChanged.connect(self._validate_keys)
            self.key_edits[action] = edit
            kgrid.addWidget(edit, r, 1)
            clear = QPushButton("Clear")
            clear.setObjectName("Ghost")
            clear.clicked.connect(lambda _=False, e=edit: e.clear())
            kgrid.addWidget(clear, r, 2)
            block = ToggleSwitch()
            block.setEnabled(can_block)
            block.setToolTip("On: other apps and games never receive this key while GameMix runs.\n"
                             "Off: GameMix reacts and the key still reaches your game."
                             if can_block else "Blocking isn't available with the current shortcut backend.")
            block.toggled.connect(self._validate_keys)
            self.key_block[action] = block
            kgrid.addWidget(block, r, 3, Qt.AlignmentFlag.AlignHCenter)
            status = label("", "Caption", wrap=True)
            status.setMinimumWidth(240)
            self.key_status[action] = status
            kgrid.addWidget(status, r, 4)
        kgrid.setColumnStretch(4, 1)
        keys.body.addLayout(kgrid)
        restore = QPushButton("Restore default shortcuts")
        restore.setObjectName("Ghost")
        restore.clicked.connect(self._restore_default_keys)
        rrow = QHBoxLayout()
        rrow.addWidget(restore)
        rrow.addStretch(1)
        keys.body.addLayout(rrow)
        self.confirm_block = self._confirm_block_dialog  # replaceable in tests
        root.addWidget(keys)

        # App
        app_card = Card("Startup & tray")
        self.sw_startup = SwitchRow("Launch GameMix when Windows starts", "Starts quietly in the system tray")
        self.sw_tray = SwitchRow("Minimise to tray when closing", "Closing the window keeps GameMix running")
        self.sw_start_min = SwitchRow("Start minimised", "Don't open the window at launch")
        self.sw_boost_reset = SwitchRow("Turn boost off when the game changes")
        for w in (self.sw_startup, self.sw_tray, self.sw_start_min, self.sw_boost_reset):
            app_card.body.addWidget(w)
        root.addWidget(app_card)

        root.addStretch(1)
        save_row = QHBoxLayout()
        self.save_msg = label("", "Caption")
        save_row.addWidget(self.save_msg, 1)
        revert = QPushButton("Revert")
        revert.clicked.connect(self.load)
        save_row.addWidget(revert)
        save = QPushButton("Save settings")
        save.setObjectName("Primary")
        save.clicked.connect(self.save)
        save_row.addWidget(save)
        root.addLayout(save_row)

        self.load()

    # ------------------------------------------------------------------ io
    def load(self) -> None:
        cfg = self.c.settings.get()
        d = self.c.profiles.default_profile()
        self.def_normal.setValue(round(d.normal_volume * 100))
        self.def_duck.setValue(round(d.duck_volume * 100))
        self.def_boost.setValue(round(d.boost_volume * 100))
        self.def_fade.setValue(d.transition_ms)
        self.sw_ducking.setChecked(cfg.discord_ducking_enabled)
        self.sensitivity.setCurrentIndex(cfg.vad_sensitivity)
        self.attack.setValue(cfg.speech_attack_ms)
        self.release.setValue(cfg.silence_release_ms)
        for action, edit in self.key_edits.items():
            edit.blockSignals(True)
            edit.setKeySequence(QKeySequence(cfg.hotkeys.get(action, "")))
            edit.blockSignals(False)
            block = self.key_block[action]
            block.blockSignals(True)
            block.setChecked(bool(cfg.hotkey_suppress.get(action)))
            block.blockSignals(False)
        from adapters.windows_startup import is_launch_on_startup_enabled

        self.sw_startup.setChecked(cfg.launch_on_startup or is_launch_on_startup_enabled())
        self.sw_tray.setChecked(cfg.minimize_to_tray)
        self.sw_start_min.setChecked(cfg.start_minimized)
        self.sw_boost_reset.setChecked(cfg.boost_resets_on_profile_change)
        self.save_msg.setText("")
        self._validate_keys()
        self.show_registration(self.c.state().hotkey_errors)

    def _bindings(self) -> dict[str, str]:
        return {a: e.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
                for a, e in self.key_edits.items()}

    def _blocks(self) -> dict[str, bool]:
        return {a: sw.isChecked() for a, sw in self.key_block.items()}

    def _describe(self, action: str, text: str) -> tuple[str, str]:
        """(note, colour) for a valid binding: explains single-key and blocking behaviour."""
        try:
            hk = parse_hotkey(text, self.c.hotkeys_support_single_keys)
        except HotkeyError:
            return "", theme.MUTED
        blocked = self.key_block[action].isChecked() and self.c.hotkeys_support_blocking
        if is_single_key(hk) and blocked:
            return f"Blocks {hk.display} in every other app", theme.WARNING
        if is_single_key(hk):
            return f"Single key: {hk.display} also reaches your game", theme.MUTED
        if blocked:
            return "Blocked from other apps", theme.MUTED
        return "", theme.MUTED

    def _validate_keys(self, *_args) -> bool:
        errors = find_conflicts(self._bindings(), self.c.hotkeys_support_single_keys)
        for action, text in self._bindings().items():
            status = self.key_status[action]
            if action in errors:
                status.setText(errors[action])
                status.setStyleSheet(f"color: {theme.DANGER};")
            elif text:
                note, colour = self._describe(action, text)
                status.setText(note)
                status.setStyleSheet(f"color: {colour};")
            else:
                status.setText("Disabled")
                status.setStyleSheet(f"color: {theme.DIM};")
        return not errors

    def show_registration(self, errors: dict) -> None:
        for action, text in self._bindings().items():
            status = self.key_status[action]
            if action in errors:
                status.setText(f"⚠ {errors[action]}")
                status.setStyleSheet(f"color: {theme.DANGER};")
            elif text:
                note, colour = self._describe(action, text)
                status.setText("✓ Active" + (f" · {note}" if note else ""))
                status.setStyleSheet(f"color: {theme.WARNING if colour == theme.WARNING else theme.SUCCESS};")
            else:
                status.setText("Disabled")
                status.setStyleSheet(f"color: {theme.DIM};")

    def _newly_blocked_single_keys(self) -> list[str]:
        """Single keys the user is about to start blocking (needs confirmation)."""
        old = self.c.settings.get()
        result = []
        for action, text in self._bindings().items():
            if not text or not self.key_block[action].isChecked():
                continue
            try:
                hk = parse_hotkey(text, self.c.hotkeys_support_single_keys)
            except HotkeyError:
                continue
            already = old.hotkey_suppress.get(action) and old.hotkeys.get(action) == text
            if is_single_key(hk) and not already:
                result.append(hk.display)
        return result

    def _confirm_block_dialog(self, keys: list[str]) -> bool:
        names = ", ".join(keys)
        answer = QMessageBox.warning(
            self, "Block keys from other apps?",
            f"GameMix will swallow {names}. Your games, chat and every other app will stop "
            f"receiving {'these keys' if len(keys) > 1 else 'this key'} while GameMix is running.\n\n"
            "For example, if M opens your map in a game, it won't any more.\n\nBlock anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def _restore_default_keys(self) -> None:
        for action, edit in self.key_edits.items():
            edit.setKeySequence(QKeySequence(DEFAULT_HOTKEYS[action]))
            self.key_block[action].setChecked(False)

    def _resume_if_no_focus(self) -> None:
        if not any(e.hasFocus() for e in self.key_edits.values()):
            self.c.resume_hotkeys()
            self.show_registration(self.c.state().hotkey_errors)

    def save(self) -> None:
        if not self._validate_keys():
            self._msg("Fix the highlighted shortcuts first.", False)
            return
        newly_blocked = self._newly_blocked_single_keys()
        if newly_blocked and not self.confirm_block(newly_blocked):
            self._msg("Not saved. Turn off Block key, or confirm to block those keys.", False)
            return
        try:
            d = self.c.profiles.default_profile()
            self.c.profiles.update(d.with_changes(
                normal_volume=self.def_normal.value() / 100, duck_volume=self.def_duck.value() / 100,
                boost_volume=self.def_boost.value() / 100, transition_ms=self.def_fade.value()))
        except (ProfileError, ValueError) as exc:
            self._msg(str(exc), False)
            return
        cfg = replace(
            self.c.settings.get(),
            discord_ducking_enabled=self.sw_ducking.isChecked(),
            vad_sensitivity=self.sensitivity.currentIndex(),
            speech_attack_ms=self.attack.value(),
            silence_release_ms=self.release.value(),
            hotkeys=self._bindings(),
            hotkey_suppress=self._blocks(),
            launch_on_startup=self.sw_startup.isChecked(),
            minimize_to_tray=self.sw_tray.isChecked(),
            start_minimized=self.sw_start_min.isChecked(),
            boost_resets_on_profile_change=self.sw_boost_reset.isChecked(),
        )
        self.c.settings.save(cfg)
        from adapters.windows_startup import set_launch_on_startup
        import sys

        startup_ok = set_launch_on_startup(cfg.launch_on_startup) if sys.platform == "win32" else True
        errors = self.c.apply_hotkeys(cfg.hotkeys, cfg.hotkey_suppress)
        self.show_registration(errors)
        if errors:
            self._msg("Saved, but some shortcuts couldn't be registered (see above).", False)
        elif not startup_ok:
            self._msg("Saved, but the Windows startup entry couldn't be updated.", False)
        else:
            self._msg("Settings saved ✓", True)

    def _msg(self, text: str, ok: bool) -> None:
        self.save_msg.setText(text)
        self.save_msg.setStyleSheet(f"color: {theme.SUCCESS if ok else theme.DANGER};")
