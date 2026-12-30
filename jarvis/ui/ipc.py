"""Single-user FIFO for short, atomic control messages. It cannot carry prompts or approvals."""

from __future__ import annotations

import fcntl
import os
import stat
from pathlib import Path

PIPE = Path(os.getenv("XDG_RUNTIME_DIR", Path.home() / ".cache")) / "jarvis-linux" / "ui.fifo"
COMMANDS = {
    "ping",
    "trigger",
    "listen",
    "once",
    "ptt-start",
    "ptt-stop",
    "hide",
    "show",
    "cancel",
    "wake",
    "quit",
}


def send(command: str) -> bool:
    if command not in COMMANDS:
        return False
    try:
        info = PIPE.lstat()
        if not stat.S_ISFIFO(info.st_mode) or info.st_uid != os.getuid():
            return False
        fd = os.open(PIPE, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if not stat.S_ISFIFO(os.fstat(fd).st_mode):
                return False
            os.write(fd, (command + "\n").encode("ascii"))
            return True
        finally:
            os.close(fd)
    except OSError:
        return False


def is_running():
    return send("ping")


class Server:
    def __init__(self, on_command):
        self.on_command = on_command
        self._fd = self._lock = None
        self.tail = b""

    def start(self):
        PIPE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if PIPE.parent.is_symlink() or PIPE.parent.stat().st_uid != os.getuid():
            raise PermissionError("Revisa el directorio de sesión de Jarvis.")
        PIPE.parent.chmod(0o700)
        self._lock = PIPE.with_suffix(".lock").open("a")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if PIPE.is_symlink() or (PIPE.exists() and not PIPE.is_fifo()):
                raise ValueError("El canal de Jarvis ya existe y no es una tubería.")
            PIPE.unlink(missing_ok=True)
            os.mkfifo(PIPE, 0o600)
            self._fd = os.open(PIPE, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
        except Exception:
            self._lock.close()
            raise

    def poll(self):
        if self._fd is None:
            return
        try:
            data = os.read(self._fd, 4096)
        except BlockingIOError:
            return
        *lines, tail = (self.tail + data).split(b"\n")
        self.tail = tail[:32]
        for line in lines:
            cmd = line.decode("ascii", "replace")
            if cmd in COMMANDS:
                self.on_command(cmd, {})

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            PIPE.unlink(missing_ok=True)
            self._lock.close()
            self._fd = None
