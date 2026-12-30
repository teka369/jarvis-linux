"""Bounded local AT-SPI traversal. Never read text buffers or password values."""

from __future__ import annotations

import time
from collections import deque

from ..desktop.session import check_active


def controls(args, _settings, activate=False):
    try:
        import gi

        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
    except (ImportError, ValueError) as exc:
        raise RuntimeError("AT-SPI no está disponible. Instala python-gobject y at-spi2-core.") from exc
    wid = check_active(args["title"])
    Atspi.init()
    Atspi.set_timeout(500, 1000)
    desktop = Atspi.get_desktop(0)
    pending = deque()
    truncated = desktop.get_child_count() > 100
    for i in range(min(100, desktop.get_child_count())):
        app = desktop.get_child_at_index(i)
        if not app:
            continue
        truncated |= app.get_child_count() > 40
        for j in range(min(app.get_child_count(), 40)):
            window = app.get_child_at_index(j)
            if window and window.get_state_set().contains(Atspi.StateType.ACTIVE):
                pending.append(window)
    if len(pending) != 1:
        raise RuntimeError("No hay una única ventana accesible activa.")
    found = []
    query = args.get("name", "").strip().casefold()
    deadline = time.monotonic() + 6
    for _ in range(1800):
        if not pending or time.monotonic() > deadline:
            break
        item = pending.popleft()
        if item.get_role() == Atspi.Role.PASSWORD_TEXT:
            continue
        states = item.get_state_set()
        if states.contains(Atspi.StateType.SHOWING) and states.contains(Atspi.StateType.ENABLED):
            action = item.get_action_iface()
            if action and action.get_n_actions() > 0:
                label = (item.get_name() or "").strip()
                if label and (
                    not query or (label.casefold() == query if activate else query in label.casefold())
                ):
                    found.append((label, item.get_role_name(), action))
        children = item.get_child_count()
        limit = max(0, 2000 - len(pending))
        truncated |= children > limit
        for i in range(min(children, limit)):
            child = item.get_child_at_index(i)
            if child:
                pending.append(child)
    if not activate:
        rows = [f"{role} | {name[:120]}" for name, role, _ in found[:60]]
        if pending or truncated:
            rows.append("Búsqueda parcial. Usa una captura si el control no aparece.")
        return "\n".join(rows) or "Sin controles visibles para esa consulta."
    if not query or pending or truncated or len(found) != 1:
        raise ValueError("Objetivo ambiguo o recorrido incompleto. Usa una captura o precisa el nombre.")
    label, _, action = found[0]
    if check_active(args["title"]) != wid or not action.do_action(0):
        raise RuntimeError("No se confirmó la acción accesible.")
    return f"Control activado por AT-SPI: {label}."
