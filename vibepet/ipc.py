"""Cross-platform local IPC client (no Qt singleton required; talks to QLocalServer on Linux & Windows)."""
from __future__ import annotations

import json
import socket
import sys
import time
from typing import Any

from . import paths


def _send_unix(target: str, payload: bytes, timeout_s: float) -> bytes | None:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout_s)
            s.connect(target)
            s.sendall(payload)
            buf = b""
            while b"\n" not in buf:
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
            return buf
    except OSError:
        return None


def _send_windows_pipe(target: str, payload: bytes) -> bytes | None:
    pipe_path = target if target.startswith(r"\\.\pipe\\") else rf"\\.\pipe\{target}"
    try:
        with open(pipe_path, "r+b", buffering=0) as f:
            f.write(payload)
            buf = b""
            while b"\n" not in buf:
                chunk = f.read(4096)
                if not chunk:
                    break
                buf += chunk
            return buf
    except OSError:
        return None


def send_event(event: dict[str, Any], *, server_name: str | None = None, timeout_ms: int = 1500) -> dict[str, Any] | None:
    """Send one JSON-line event to a running VibePet instance and return its reply dict, or None."""
    target = server_name or paths.ipc_server_name()
    payload = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
    raw = _send_windows_pipe(target, payload) if sys.platform == "win32" else _send_unix(target, payload, timeout_ms / 1000.0)
    if not raw:
        return None
    try:
        return json.loads(raw.split(b"\n", 1)[0].decode("utf-8", "replace"))
    except ValueError:
        return None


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
