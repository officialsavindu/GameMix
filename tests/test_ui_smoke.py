"""Headless smoke test of the PySide6 UI in demo mode (skipped if Qt can't load)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from tests.helpers import wait_until  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from app import theme
    app.setStyleSheet(theme.STYLESHEET)
    return app


@pytest.fixture
def ui(qapp, tmp_path):
    from app.tray import Tray
    from app.window import MainWindow
    from core.bootstrap import build_controller

    c = build_controller(tmp_path / "ui.db", demo=True)
    w = MainWindow(c)
    tray = Tray(c, w)
    w.tray_available = True
    c.start()
    w.show()
    yield c, w, tray, qapp
    c.shutdown()
    w.request_quit()


def pump(app, cond, timeout=5):
    return wait_until(lambda: (app.processEvents(), cond())[1], timeout=timeout, interval=0.02)


def test_dashboard_reflects_state_and_buttons_work(ui):
    c, w, tray, app = ui
    assert pump(app, lambda: c.state().spotify_connected)
    w.dashboard.btn_mute.click()
    assert pump(app, lambda: w.dashboard.mode_label.text() == "MUTED")
    assert tray.a_mute.isChecked()
    w.dashboard.btn_mute.click()
    w.dashboard.btn_boost.click()
    assert pump(app, lambda: c.state().manual_boost and not c.state().manual_mute)
    w.dashboard.btn_reset.click()
    assert pump(app, lambda: not c.state().manual_boost)


def test_profiles_page_create_and_validation(ui):
    c, w, _, app = ui
    w.go_to(1)
    p = w.profiles
    p._new()
    p.name.setText("CS2")
    p._save()
    assert "executable" in p.message.text()
    p._append_exe("cs2")
    p._save()
    assert c.profiles.get("CS2").executables == ("cs2.exe",)


def test_settings_page_conflicts_and_save(ui):
    c, w, _, app = ui
    from PySide6.QtGui import QKeySequence
    w.go_to(2)
    s = w.settings
    s.key_edits["toggle_boost"].setKeySequence(QKeySequence("Ctrl+Alt+M"))
    s.save()
    assert "Fix" in s.save_msg.text()
    s.key_edits["toggle_boost"].setKeySequence(QKeySequence("Ctrl+Shift+F9"))
    s.release.setValue(1500)
    s.def_normal.setValue(60)
    s.save()
    assert c.settings.get().hotkeys["toggle_boost"] == "Ctrl+Shift+F9"
    assert c.settings.get().silence_release_ms == 1500
    assert c.profiles.default_profile().normal_volume == pytest.approx(0.60)


def test_close_minimises_to_tray(ui):
    c, w, _, app = ui
    w.close()
    app.processEvents()
    assert not w.isVisible()
    w.toggle_visibility()
    assert w.isVisible()


def test_settings_single_key_block_needs_confirmation(ui):
    c, w, _, app = ui
    from PySide6.QtGui import QKeySequence
    w.go_to(2)
    s = w.settings
    assert "Block key" in s.notice.text()
    s.key_edits["toggle_mute"].setKeySequence(QKeySequence("M"))
    assert "also reaches your game" in s.key_status["toggle_mute"].text()
    s.key_block["toggle_mute"].setChecked(True)
    assert "Blocks M" in s.key_status["toggle_mute"].text()
    asked = []
    s.confirm_block = lambda keys: (asked.append(keys), False)[1]
    s.save()
    assert asked == [["M"]] and "Not saved" in s.save_msg.text()
    assert c.settings.get().hotkeys["toggle_mute"] != "M"
    s.confirm_block = lambda keys: True
    s.save()
    assert c.settings.get().hotkeys["toggle_mute"] == "M"
    assert c.settings.get().hotkey_suppress["toggle_mute"] is True
    assert "✓ Active" in s.key_status["toggle_mute"].text()
    asked.clear()
    s.confirm_block = lambda keys: (asked.append(keys), True)[1]
    s.save()  # already blocked: no second confirmation
    assert asked == []


def test_settings_duplicate_single_keys_refused(ui):
    c, w, _, app = ui
    from PySide6.QtGui import QKeySequence
    w.go_to(2)
    s = w.settings
    s.key_edits["toggle_mute"].setKeySequence(QKeySequence("M"))
    s.key_edits["toggle_boost"].setKeySequence(QKeySequence("M"))
    s.save()
    assert "Fix" in s.save_msg.text()
    assert "twice" in s.key_status["toggle_boost"].text()
