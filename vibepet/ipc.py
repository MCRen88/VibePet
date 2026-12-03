"""Cross-platform local IPC using Qt's QLocalSocket / QLocalServer (Unix sockets on Linux, named pipes on Windows)."""
from __future__ import annotations

import json
import time
from typing import Any

from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket

from . import paths


def _ensure_qt_core() -> None:
    if QCoreApplication.instance() is None:
        QCoreApplication([])


def send_event(event: dict[str, Any], *, server_name: str | None = None, timeout_ms: int = 1500) -> dict[str, Any] | None:
    """Send one JSON-line event to a running VibePet instance and return its reply dict, or None."""
    _ensure_qt_core()
    target = server_name or paths.ipc_server_name()
    sock = QLocalSocket()
    sock.connectToServer(target)
    if not sock.waitForConnected(min(timeout_ms, 500)):
        sock.abort()
        return None
    try:
        payload = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
        sock.write(payload)
        sock.flush()
        if not sock.waitForBytesWritten(timeout_ms):
            return None
        buf = b""
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while b"\n" not in buf and time.monotonic() < deadline:
            remaining = max(50, int((deadline - time.monotonic()) * 1000))
            if not sock.waitForReadyRead(remaining):
                break
            buf += bytes(sock.readAll())
        if not buf:
            return None
        return json.loads(buf.split(b"\n", 1)[0].decode("utf-8", "replace"))
    except (OSError, ValueError):
        return None
    finally:
        sock.abort()


def is_running(server_name: str | None = None) -> bool:
    return send_event({"type": "status"}, server_name=server_name, timeout_ms=400) is not None


def stop_running(wait_s: float = 5.0, server_name: str | None = None) -> bool:
    if not is_running(server_name=server_name):
        return True
    send_event({"type": "quit"}, server_name=server_name, timeout_ms=800)
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if not is_running(server_name=server_name):
            return True
        time.sleep(0.2)
    return False
