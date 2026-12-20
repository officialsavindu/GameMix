"""Profiles page: create / edit / delete game profiles."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)

from app.widgets import Card, PercentSlider, label
from core.controller import GameMixController
from core.profile_manager import ProfileError
from models.profile import Profile, normalize_exe


class ProfilesPage(QWidget):
    def __init__(self, controller: GameMixController) -> None:
        super().__init__()
        self.setObjectName("Page")
        self.c = controller
        self._editing: Optional[Profile] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 28)
        root.setSpacing(18)
        root.addWidget(label("Profiles", "PageTitle"))
        root.addWidget(label("Each game gets its own music, ducking and boost volumes. "
                             "GameMix switches automatically when the game starts.", "PageSubtitle", wrap=True))

        body = QHBoxLayout()
        body.setSpacing(18)

        # list
        list_card = Card("Game profiles")
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_select)
        list_card.body.addWidget(self.list, 1)
        new_btn = QPushButton("+  New profile")
        new_btn.setObjectName("Primary")
        new_btn.clicked.connect(self._new)
        list_card.body.addWidget(new_btn)
        list_card.setFixedWidth(290)
        body.addWidget(list_card)

        # editor
        ed = Card("Profile settings")
        ed.body.setSpacing(14)
        ed.body.addWidget(label("Name", "Caption"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Counter-Strike 2")
        ed.body.addWidget(self.name)

        ed.body.addWidget(label("Game executables", "Caption"))
        exe_row = QHBoxLayout()
        self.exes = QListWidget()
        self.exes.setFixedHeight(96)
        exe_row.addWidget(self.exes, 1)
        exe_btns = QVBoxLayout()
        self.btn_add_exe = QPushButton("Add…")
        self.btn_pick_exe = QPushButton("From running apps…")
        self.btn_del_exe = QPushButton("Remove")
        self.btn_del_exe.setObjectName("Ghost")
        self.btn_add_exe.clicked.connect(self._add_exe)
        self.btn_pick_exe.clicked.connect(self._pick_exe)
        self.btn_del_exe.clicked.connect(self._remove_exe)
        for b in (self.btn_add_exe, self.btn_pick_exe, self.btn_del_exe):
            exe_btns.addWidget(b)
        exe_btns.addStretch(1)
        exe_row.addLayout(exe_btns)
        ed.body.addLayout(exe_row)

        sliders = QHBoxLayout()
        sliders.setSpacing(24)
        self.normal = PercentSlider("Normal", "Music volume while playing")
        self.duck = PercentSlider("Ducking", "When a friend speaks")
        self.boost = PercentSlider("Boost", "Manual boost toggle")
        for s in (self.normal, self.duck, self.boost):
            sliders.addWidget(s, 1)
        ed.body.addLayout(sliders)

        trans_row = QHBoxLayout()
        tcol = QVBoxLayout()
        tcol.addWidget(label("Fade duration", "ValueLarge"))
        tcol.addWidget(label("How long volume changes take", "Hint"))
        trans_row.addLayout(tcol, 1)
        self.transition = QSpinBox()
        self.transition.setRange(0, 5000)
        self.transition.setSingleStep(50)
        self.transition.setSuffix(" ms")
        self.transition.setFixedWidth(120)
        trans_row.addWidget(self.transition)
        ed.body.addLayout(trans_row)

        ed.body.addStretch(1)
        self.message = label("", "Caption", wrap=True)
        ed.body.addWidget(self.message)
        actions = QHBoxLayout()
        self.btn_delete = QPushButton("Delete profile")
        self.btn_delete.setObjectName("Danger")
        self.btn_delete.clicked.connect(self._delete)
        actions.addWidget(self.btn_delete)
        actions.addStretch(1)
        self.btn_save = QPushButton("Save profile")
        self.btn_save.setObjectName("Primary")
        self.btn_save.clicked.connect(self._save)
        actions.addWidget(self.btn_save)
        ed.body.addLayout(actions)
        body.addWidget(ed, 1)
        root.addLayout(body, 1)

        self.reload()

    # ----------------------------------------------------------------- data
    def reload(self, select_name: Optional[str] = None) -> None:
        current = select_name or (self._editing.name if self._editing else None)
        self._profiles = self.c.profiles.list_profiles()
        self.list.blockSignals(True)
        self.list.clear()
        row_to_select = 0
        for i, p in enumerate(self._profiles):
            sub = "Used when no game is running" if p.is_default else (
                f"{len(p.executables)} executable{'s' if len(p.executables) != 1 else ''}")
            item = QListWidgetItem(f"{p.name}\n{sub}")
            item.setData(Qt.ItemDataRole.UserRole, p.id)
            self.list.addItem(item)
            if current and p.name.lower() == current.lower():
                row_to_select = i
        self.list.blockSignals(False)
        if self._profiles:
            self.list.setCurrentRow(row_to_select)
            self._on_select(row_to_select)

    def _on_select(self, row: int) -> None:
        if row < 0 or row >= len(self._profiles):
            return
        self._load(self._profiles[row])

    def _load(self, p: Optional[Profile]) -> None:
        self._editing = p
        is_default = bool(p and p.is_default)
        self.name.setText(p.name if p else "")
        self.name.setEnabled(not is_default)
        self.exes.clear()
        for e in (p.executables if p else ()):
            self.exes.addItem(e)
        for w in (self.exes, self.btn_add_exe, self.btn_pick_exe, self.btn_del_exe):
            w.setEnabled(not is_default)
        self.normal.setValue(round((p.normal_volume if p else 0.70) * 100))
        self.duck.setValue(round((p.duck_volume if p else 0.20) * 100))
        self.boost.setValue(round((p.boost_volume if p else 0.85) * 100))
        self.transition.setValue(p.transition_ms if p else 300)
        self.btn_delete.setEnabled(bool(p and p.id is not None and not is_default))
        self.message.setText("The Default profile applies when no game is detected." if is_default else "")
        self.message.setObjectName("Caption")
        self.message.setStyleSheet("")

    def _form_profile(self) -> Profile:
        exes = tuple(self.exes.item(i).text() for i in range(self.exes.count()))
        base = self._editing
        return Profile(
            name=self.name.text(),
            normal_volume=self.normal.value() / 100,
            duck_volume=self.duck.value() / 100,
            boost_volume=self.boost.value() / 100,
            transition_ms=self.transition.value(),
            executables=exes,
            is_default=bool(base and base.is_default),
            id=base.id if base else None,
        )

    def _flash(self, text: str, ok: bool) -> None:
        self.message.setText(text)
        self.message.setStyleSheet(f"color: {'#2BD67B' if ok else '#FF4D6A'};")

    # -------------------------------------------------------------- actions
    def _new(self) -> None:
        self.list.clearSelection()
        self._load(None)
        self.name.setFocus()
        self._flash("New profile — give it a name and add the game's .exe.", True)

    def _save(self) -> None:
        try:
            profile = self._form_profile()
            if profile.id is None:
                if not profile.executables:
                    raise ProfileError("Add at least one game executable")
                saved = self.c.profiles.create(profile)
            else:
                saved = self.c.profiles.update(profile)
        except (ProfileError, ValueError) as exc:
            self._flash(str(exc), False)
            return
        self._editing = saved
        self.reload(saved.name)
        self._flash("Saved ✓", True)

    def _delete(self) -> None:
        p = self._editing
        if not p or p.id is None:
            return
        if QMessageBox.question(self, "Delete profile", f"Delete the '{p.name}' profile?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            self.c.profiles.delete(p.id)
        except ProfileError as exc:
            self._flash(str(exc), False)
            return
        self._editing = None
        self.reload()

    def _add_exe(self) -> None:
        text, ok = QInputDialog.getText(self, "Add executable", "Game process name (e.g. cs2.exe):")
        if ok and text.strip():
            self._append_exe(text)

    def _pick_exe(self) -> None:
        try:
            from adapters.process_monitor import running_process_names

            names = sorted(running_process_names())
        except Exception:
            names = []
        if not names:
            self._flash("Couldn't list running apps.", False)
            return
        name, ok = QInputDialog.getItem(self, "Running apps", "Pick the game's process:", names, 0, False)
        if ok and name:
            self._append_exe(name)

    def _append_exe(self, name: str) -> None:
        exe = normalize_exe(name)
        existing = {self.exes.item(i).text() for i in range(self.exes.count())}
        if exe and exe not in existing:
            self.exes.addItem(exe)

    def _remove_exe(self) -> None:
        for item in self.exes.selectedItems():
            self.exes.takeItem(self.exes.row(item))
