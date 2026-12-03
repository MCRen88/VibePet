"""CLI entrypoint for VibePet."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import APP_NAME, __version__, ipc, paths
from .platform import create_platform_adapter
from .platform.base import PlatformAdapter
from .skins import SkinManager, find_ffmpeg

LOG_LIMIT = 1_000_000


def _open_log() -> None:
    if sys.stderr.isatty():
        return
    try:
        log = paths.log_file()
        log.parent.mkdir(parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size > LOG_LIMIT:
            log.replace(log.with_suffix(".log.1"))
        fh = open(log, "a", buffering=1, encoding="utf-8")
        fh.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} start (pid {os.getpid()}) ---\n")
        os.dup2(fh.fileno(), 1)
        os.dup2(fh.fileno(), 2)
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vibepet", description=f"{APP_NAME} v{__version__}")
    parser.add_argument("--skin", help="Start with a specific skin ID")
    parser.add_argument("--status", action="store_true", help="Print status of a running instance")
    parser.add_argument("--stop", action="store_true", help="Stop a running instance")
    parser.add_argument("--restart", action="store_true", help="Restart a running instance")
    parser.add_argument("--check", action="store_true", help="Run diagnostics and exit")
    parser.add_argument("--send", help="Send a JSON event to the running instance")
    parser.add_argument("--autostart", choices=["on", "off", "status"], help="Manage start-at-login")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = parser.parse_args(argv)

    if args.autostart:
        adapter = create_platform_adapter()
        if args.autostart in ("on", "off"):
            adapter.set_autostart(args.autostart == "on")
        print("autostart:", "on" if adapter.autostart_enabled() else "off")
        return 0

    if args.status:
        r = ipc.send_event({"type": "status"})
        if r is None:
            print(f"{APP_NAME} is not running")
            return 1
        print(
            f"running: name={r.get('name')} skin={r.get('skin')} theme={r.get('theme') or '-'} "
            f"posture={r.get('posture')} mood={r.get('mood')} playing={r.get('playing')}"
        )
        return 0

    if args.stop:
        ok = ipc.stop_running()
        print("stopped" if ok else "did not stop in time")
        return 0 if ok else 1

    if args.send:
        try:
            ev = json.loads(args.send)
        except ValueError as exc:
            print(f"invalid JSON: {exc}", file=sys.stderr)
            return 2
        r = ipc.send_event(ev)
        if r is None:
            print(f"{APP_NAME} is not running", file=sys.stderr)
            return 1
        print(json.dumps(r, ensure_ascii=False))
        return 0

    if args.check:
        skins = SkinManager().discover()
        print(f"[{'ok  ' if PlatformAdapter.has_display() else 'FAIL'}] display")
        print(f"[{'ok  ' if find_ffmpeg() else 'warn'}] ffmpeg: {find_ffmpeg() or 'not found'}")
        print(f"[{'ok  ' if skins else 'FAIL'}] skins: {len(skins)} ({', '.join(s.skin_id for s in skins)})")
        running = ipc.is_running()
        print(f"[info] instance: {'running' if running else 'not running'}")
        return 0 if (PlatformAdapter.has_display() and skins) else 1

    if args.restart and not ipc.stop_running():
        print("the running instance did not quit", file=sys.stderr)
        return 1

    if ipc.is_running():
        print(f"{APP_NAME} is already running", file=sys.stderr)
        return 0

    _open_log()
    from .app import run_gui
    return run_gui(skin_override=args.skin)


if __name__ == "__main__":
    sys.exit(main())
