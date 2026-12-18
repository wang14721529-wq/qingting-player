# -*- coding: utf-8 -*-
"""Tests for local IPC helpers and live QLocalServer/QLocalSocket roundtrip."""

from __future__ import annotations

import os
import threading
import uuid

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QTimer

from qingting.ipc import IpcServer, resolve_ipc_name, send_ipc_command


def test_resolve_ipc_name(monkeypatch):
    monkeypatch.delenv("QINGTING_IPC_NAME", raising=False)
    assert resolve_ipc_name() == "qingting_ipc"
    monkeypatch.setenv("QINGTING_IPC_NAME", "custom_env_ipc")
    assert resolve_ipc_name() == "custom_env_ipc"
    assert resolve_ipc_name("explicit_ipc") == "explicit_ipc"


def test_ipc_server_client_roundtrip():
    app = QCoreApplication.instance() or QCoreApplication([])
    sock_name = f"qingting_test_{uuid.uuid4().hex[:12]}"
    received = []

    def handler(cmd: str) -> str:
        received.append(cmd)
        return f"echo:{cmd}"

    server = IpcServer(handler, ipc_name=sock_name)
    assert server.start() is True

    result = {}

    def client_worker():
        result["reply"] = send_ipc_command("state", ipc_name=sock_name, timeout_ms=2000)

    t = threading.Thread(target=client_worker, daemon=True)
    t.start()

    # Pump Qt event loop until worker completes (max 3s)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(app.quit)
    timer.start(3000)
    while t.is_alive():
        app.processEvents()
        t.join(timeout=0.02)
    timer.stop()
    server.stop()

    assert received == ["state"]
    assert result.get("reply") == "echo:state"
