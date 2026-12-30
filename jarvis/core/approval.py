"""Decisions originate in the controlling TTY or the Qt main thread, never in model output."""

from __future__ import annotations

import json
import sys
from contextvars import ContextVar
from typing import Callable

Reviewer = Callable[[str, dict], bool]
reviewer: ContextVar[Reviewer | None] = ContextVar("reviewer", default=None)
cancelled: ContextVar[Callable[[], bool]] = ContextVar("cancelled", default=lambda: False)


class Declined(Exception):
    pass


def approve(name: str, args: dict) -> None:
    check = reviewer.get()
    if cancelled.get()():
        raise Declined
    if check is not None:
        ok = check(name, args)
    elif sys.stdin.isatty():
        print("Solicitud de Jarvis", name, json.dumps(args, indent=2, ensure_ascii=True))
        try:
            ok = input("Escribe ACEPTAR para autorizar esta acción > ").strip() == "ACEPTAR"
        except EOFError:
            ok = False
    else:
        ok = False
    if not ok or cancelled.get()():
        raise Declined
