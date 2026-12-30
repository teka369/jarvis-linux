"""A single EGL context owned by one thread, with at most one outstanding frame."""

from __future__ import annotations

from queue import Queue
from threading import Thread

from ...core.log import log


class Renderer:
    def __init__(self):
        self.request = Queue(maxsize=1)
        self.frame = None
        self.failed = False
        self.software = False
        self.busy = False
        self.stopped = False
        self.last_key = None
        self.thread = Thread(target=self._loop, name="jarvis-render", daemon=True)
        self.thread.start()

    def submit(self, *key):
        if self.failed or self.stopped or self.busy or key == self.last_key:
            return
        self.last_key, self.busy = key, True
        self.request.put_nowait(key)

    def close(self):
        self.stopped = True
        if not self.request.full():
            self.request.put_nowait(None)
        self.thread.join(timeout=1)

    def _loop(self):
        try:
            from .companion import Companion

            model = Companion()
            self.software = model.software
            while not self.stopped:
                args = self.request.get()
                if args is None:
                    break
                data = model.frame(*args)
                self.frame = data, model.size
                self.busy = False
        except Exception as exc:
            self.failed = True
            log("RENDER_FALLBACK", kind=type(exc).__name__)
