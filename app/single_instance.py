"""Single-instance guard: a second launch tells the first one to show itself."""
from __future__ import annotations

import getpass
from typing import Callable

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    def __init__(self, app_id: str = "GameMix") -> None:
        super().__init__()
        try:
            user = getpass.getuser()
        except Exception:
            user = "user"
        self.name = f"{app_id}-{user}-single-instance"
        self._server: QLocalServer | None = None
        self.on_activate: Callable[[], None] = lambda: None

    def acquire(self) -> bool:
        """True if we are the primary instance. False => another one was signalled."""
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if sock.waitForConnected(300):
            sock.write(b"show")
            sock.flush()
            sock.waitForBytesWritten(300)
            sock.disconnectFromServer()
            return False
        QLocalServer.removeServer(self.name)  # clear stale socket after a crash
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)
        return self._server.listen(self.name)

    def _on_connection(self) -> None:
        while self._server and self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            conn.readyRead.connect(lambda c=conn: (c.readAll(), self.on_activate()))
            conn.disconnected.connect(conn.deleteLater)
