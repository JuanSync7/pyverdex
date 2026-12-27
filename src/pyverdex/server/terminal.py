"""
title: Web terminal over WebSocket
summary: Forks an interactive shell on a pty in the project directory and relays keystrokes, resize messages and shell output over a WebSocket.

A pty-backed web terminal bridged over a WebSocket.

Spawns an interactive shell in the project directory so you can run pytest /
``pyverdex run`` straight from the browser. The client (xterm.js) sends raw
keystrokes as text/binary and ``{"type":"resize","rows","cols"}`` JSON for
window resizes; the shell's output is streamed back as binary frames.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import os
import pty
import signal
import struct
import termios
import threading
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect

from pyverdex.childenv import ChildEnvError, build_child_env


def _set_winsize(fd: int, rows: int, cols: int) -> None:
    with contextlib.suppress(OSError):  # noqa: DROP002 -- a resize on a pty that has just closed; the session is ending
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


async def pty_terminal(ws: WebSocket, cwd: str, *, shell: Optional[str] = None) -> None:
    """Accept the WebSocket, start a shell in cwd on a pty, and bridge input and output until either side closes."""
    shell = shell or os.environ.get("SHELL", "/bin/bash")
    await ws.accept()
    # Built before the fork: a refusal here must reach the client, not leave a
    # second copy of the server running in the child. The terminal is not a
    # run, so it gets the allowlist and no run's pass-through list.
    try:
        env = build_child_env(
            extra={"TERM": "xterm-256color", "PYVERDEX_WEB_TERMINAL": "1"}
        )
    except ChildEnvError as exc:
        await ws.close(code=1011, reason=str(exc)[:120])
        return

    pid, fd = pty.fork()
    if pid == 0:  # child → become the shell, or end; never return into the server
        try:
            with contextlib.suppress(OSError):  # noqa: DROP002 -- the shell still starts, in the server's folder, and the user sees where they are
                os.chdir(cwd)
            os.execvpe(shell, [shell, "-i"], env)
        finally:
            os._exit(1)

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[bytes | None] = asyncio.Queue()
    stop = threading.Event()

    def reader() -> None:
        while not stop.is_set():
            try:
                data = os.read(fd, 65536)
            except OSError:  # noqa: DROP001 -- a read error on the pty means the shell ended; the loop ends with it
                break
            if not data:
                break
            loop.call_soon_threadsafe(queue.put_nowait, data)
        loop.call_soon_threadsafe(queue.put_nowait, None)

    threading.Thread(target=reader, daemon=True).start()

    async def to_client() -> None:
        while True:
            data = await queue.get()
            if data is None:
                break
            try:
                await ws.send_bytes(data)
            except Exception:  # noqa: BLE001 — client gone
                break

    sender = asyncio.create_task(to_client())
    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            text = msg.get("text")
            if text is not None:
                try:
                    obj = json.loads(text)
                except (json.JSONDecodeError, TypeError):
                    os.write(fd, text.encode())
                    continue
                if isinstance(obj, dict) and obj.get("type") == "resize":
                    _set_winsize(fd, int(obj.get("rows", 24)), int(obj.get("cols", 80)))
                elif isinstance(obj, dict) and obj.get("type") == "input":
                    os.write(fd, str(obj.get("data", "")).encode())
                else:
                    os.write(fd, text.encode())
            elif msg.get("bytes") is not None:
                os.write(fd, msg["bytes"])
    except WebSocketDisconnect:  # noqa: DROP001 -- the client closing the socket is how a session ends
        pass
    finally:
        stop.set()
        with contextlib.suppress(ProcessLookupError):  # noqa: DROP002 -- the shell already ended
            os.kill(pid, signal.SIGKILL)
        with contextlib.suppress(OSError):  # noqa: DROP002 -- the pty is already closed
            os.close(fd)
        sender.cancel()


__all__ = ["pty_terminal"]
