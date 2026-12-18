# -*- coding: utf-8 -*-
"""Single-instance guard and local IPC server/client over ``QLocalServer``."""

from __future__ import annotations

import os
import sys
from typing import Callable, Optional, Tuple

from PyQt6.QtCore import QCoreApplication, QObject, QSharedMemory
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

DEFAULT_IPC_NAME = "qingting_ipc"
DEFAULT_SHM_KEY = "qingting_single"


def resolve_ipc_name(ipc_name: Optional[str] = None) -> str:
    """Resolve the local socket server name (CLI arg > env var > default)."""
    if ipc_name and str(ipc_name).strip():
        return str(ipc_name).strip()
    env = os.environ.get("QINGTING_IPC_NAME", "").strip()
    return env or DEFAULT_IPC_NAME


def send_ipc_command(
    cmd: str,
    *,
    ipc_name: Optional[str] = None,
    timeout_ms: int = 1500,
) -> Optional[str]:
    """Send a command to a running Qingting instance and return its reply."""
    if QCoreApplication.instance() is None:
        QCoreApplication(sys.argv[:1])
    name = resolve_ipc_name(ipc_name)
    sock = QLocalSocket()
    try:
        sock.connectToServer(name)
        if not sock.waitForConnected(400):
            return None
        sock.write(str(cmd).encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.waitForReadyRead(timeout_ms)
        data = bytes(sock.readAll()).decode("utf-8", "ignore")
        sock.disconnectFromServer()
        return data
    except Exception:
        return None


class IpcServer(QObject):
    """Thin ``QLocalServer`` wrapper dispatching incoming text commands."""

    def __init__(
        self,
        handler: Callable[[str], Optional[str]],
        *,
        ipc_name: Optional[str] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._handler = handler
        self.name = resolve_ipc_name(ipc_name)
        self._server: Optional[QLocalServer] = None

    def start(self) -> bool:
        QLocalServer.removeServer(self.name)
        self._server = QLocalServer(self)
        if not self._server.listen(self.name):
            self._server = None
            return False
        self._server.newConnection.connect(self._on_connection)
        return True

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.close()
            except Exception:
                pass
            self._server = None
        QLocalServer.removeServer(self.name)

    def _on_connection(self) -> None:
        if self._server is None:
            return
        conn = self._server.nextPendingConnection()
        if not conn:
            return
        conn.waitForReadyRead(300)
        data = bytes(conn.readAll()).decode("utf-8", "ignore").strip()
        reply = self._handler(data)
        if reply is not None:
            try:
                conn.write(str(reply).encode("utf-8"))
                conn.flush()
                conn.waitForBytesWritten(300)
            except Exception:
                pass
        conn.disconnectFromServer()


class SingleInstanceGuard:
    """Ensure only one interactive Qingting instance runs at a time."""

    def __init__(
        self,
        *,
        shm_key: Optional[str] = None,
        ipc_name: Optional[str] = None,
    ) -> None:
        self.ipc_name = resolve_ipc_name(ipc_name)
        self.shm_key = shm_key or f"{self.ipc_name}_single"
        self._mem = QSharedMemory(self.shm_key)

    def acquire_or_activate(self) -> Tuple[bool, str]:
        """Try to acquire the instance lock.

        Returns ``(True, reason)`` if this process should continue starting, or
        ``(False, reason)`` if an existing running instance was notified to show.
        """
        if self._mem.attach():
            shown = False
            try:
                sock = QLocalSocket()
                sock.connectToServer(self.ipc_name)
                if sock.waitForConnected(500):
                    shown = True
                    sock.write(b"show")
                    sock.flush()
                    sock.waitForBytesWritten(300)
                sock.disconnectFromServer()
            except Exception:
                pass
            self._mem.detach()
            if shown:
                return False, "already_running"
            # Previous crash left a stale shared-memory handle; continue cleanly.
        if not self._mem.create(1):
            return True, "shm_create_fallback"
        return True, "acquired"

    def release(self) -> None:
        try:
            if self._mem.isAttached():
                self._mem.detach()
        except Exception:
            pass
