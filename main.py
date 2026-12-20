"""GameMix — Windows gaming audio controller.

    python main.py              normal start
    python main.py --minimized  start in the tray (used by Windows startup)
    python main.py --demo       simulated Spotify/Discord (explore the UI anywhere)
    python main.py --debug      verbose logs
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

# Make imports work for `python main.py`, pythonw and PyInstaller builds.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.logging_setup import setup_logging  # noqa: E402

log = logging.getLogger("gamemix")


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "GameMix"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="GameMix")
    parser.add_argument("--minimized", action="store_true")
    parser.add_argument("--demo", action="store_true", help="simulated Spotify and Discord")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--db", default=None, help="custom database path")
    args = parser.parse_args(argv)

    setup_logging(logging.DEBUG if args.debug else logging.INFO, str(data_dir() / "logs" / "gamemix.log"))
    log.info("GameMix starting", extra={"fields": {"demo": args.demo, "python": sys.version.split()[0]}})

    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GameMix.AudioController")
        except Exception:
            pass

    from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

    app = QApplication(sys.argv[:1])
    app.setApplicationName("GameMix")
    app.setQuitOnLastWindowClosed(False)

    from app.single_instance import SingleInstance

    instance = SingleInstance("GameMix-demo" if args.demo else "GameMix")
    if not instance.acquire():
        log.info("another instance is running; asked it to show itself")
        return 0

    from app import theme
    from app.icons import app_icon
    from app.tray import Tray
    from app.window import MainWindow
    from core.bootstrap import build_controller

    app.setStyleSheet(theme.STYLESHEET)
    app.setWindowIcon(app_icon())

    db_path = args.db or (str(data_dir() / "gamemix-demo.db") if args.demo else None)
    try:
        controller = build_controller(db_path, demo=args.demo)
    except Exception as exc:
        log.exception("startup failed")
        QMessageBox.critical(None, "GameMix", f"GameMix could not start:\n{exc}")
        return 1

    window = MainWindow(controller)
    tray = Tray(controller, window)
    window.tray_available = QSystemTrayIcon.isSystemTrayAvailable()
    if window.tray_available:
        tray.show()
    instance.on_activate = window.bring_to_front

    from PySide6.QtCore import QObject, Signal

    class UiBridge(QObject):
        request = Signal(str)  # emitted from the hotkey thread, delivered on the GUI thread

    bridge = UiBridge()
    bridge.request.connect(lambda action: window.toggle_visibility() if action == "toggle_window" else None)
    controller.set_ui_request_handler(bridge.request.emit)

    def shutdown() -> None:
        tray.hide()
        controller.shutdown()
        log.info("GameMix stopped")

    window.quit_requested.connect(app.quit)
    app.aboutToQuit.connect(shutdown)

    controller.start()
    if args.minimized or controller.settings.get().start_minimized:
        if not window.tray_available:
            window.show()
    else:
        window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
