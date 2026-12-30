from __future__ import annotations

import json
import shutil
from dataclasses import asdict

from ..core.permissions import Capability as Cap
from ..desktop import session as desk
from .base import Tool
from .controls import controls
from .screen import visual_click


def extra_desktop_tools() -> list[Tool]:
    string, integer = {"type": "string"}, {"type": "integer"}
    title = {"title": string}
    control = [Cap.EXECUTE, Cap.CONTROL]
    inspect = [Cap.READ, Cap.SENSITIVE]

    def tool(name, description, props, required, caps, handler):
        return Tool(
            name, description, {"type": "object", "properties": props, "required": required}, caps, handler
        )

    return [
        tool(
            "desktop_status",
            "Sesión y monitores con geometría lógica, escala y herramientas disponibles.",
            {},
            [],
            [Cap.READ],
            _status,
        ),
        tool(
            "list_windows",
            "Identificadores y títulos de ventanas.",
            {},
            [],
            inspect,
            lambda a, s: json.dumps(desk.windows(), ensure_ascii=False),
        ),
        tool(
            "focus_window",
            "Enfoca una ventana por título único o ID y comprueba el foco.",
            title,
            ["title"],
            control,
            lambda a, s: desk.window_action(a["title"]),
        ),
        tool(
            "close_window",
            "Cierra una ventana por título único o ID verificado.",
            title,
            ["title"],
            control,
            lambda a, s: desk.window_action(a["title"], close=True),
        ),
        tool(
            "list_controls",
            "Controles accesibles de la ventana activa. Filtro de nombre opcional.",
            {**title, "name": string},
            ["title"],
            inspect,
            controls,
        ),
        tool(
            "activate_control",
            "Pulsa un control visible único por nombre exacto, usando accesibilidad.",
            {**title, "name": string},
            ["title", "name"],
            control,
            lambda a, s: controls(a, s, True),
        ),
        tool(
            "click_point",
            "Clic en coordenadas lógicas globales proporcionadas por el usuario.",
            {
                **title,
                "x": integer,
                "y": integer,
                "button": {"type": "string", "enum": ["left", "right", "middle"]},
            },
            ["title", "x", "y"],
            control,
            lambda a, s: desk.click(a["x"], a["y"], desk.check_active(a["title"]), a.get("button", "left")),
        ),
        tool(
            "visual_click",
            "Localiza un control por descripción, muestra una vista previa y comprueba que no cambie.",
            {**title, "target": string, "monitor": string},
            ["title", "target"],
            [*control, Cap.NETWORK],
            visual_click,
        ),
        tool(
            "scroll_screen",
            "Desplaza la vista bajo el puntero. amount entre 1 y 12.",
            {**title, "direction": {"type": "string", "enum": ["up", "down"]}, "amount": integer},
            ["title", "direction"],
            control,
            _scroll,
        ),
        tool(
            "send_keys",
            "Atajo, por ejemplo ctrl+l, ctrl+shift+p, enter o alt+f4.",
            {**title, "keys": string},
            ["title", "keys"],
            control,
            _keys,
        ),
        tool(
            "type_text",
            "Escribe una línea en el campo enfocado, sin pulsar Enter.",
            {**title, "text": string},
            ["title", "text"],
            control,
            _type,
        ),
    ]


def _status(_args, _settings):
    return json.dumps(
        {
            "session": desk.desktop(),
            "monitors": [asdict(m) for m in desk.monitors()],
            "available": [
                cmd for cmd in ("grim", "kdotool", "wtype", "ydotool", "spectacle") if shutil.which(cmd)
            ],
        }
    )


def _scroll(args, _settings):
    wid = desk.check_active(args["title"])
    amount = min(12, max(1, args.get("amount", 3)))
    up = args["direction"] == "up"
    desk.check_pointer(wid)
    if desk.x11():
        desk.run("xdotool", "click", "--repeat", str(amount), "4" if up else "5")
    else:
        desk.run("ydotool", "mousemove", "-w", "--", "0", str(amount if up else -amount))
    return f"Desplazamiento enviado ({amount})."


CODES = {
    "ctrl": 29,
    "shift": 42,
    "alt": 56,
    "super": 125,
    "tab": 15,
    "enter": 28,
    "esc": 1,
    "backspace": 14,
    "space": 57,
    "left": 105,
    "right": 106,
    "up": 103,
    "down": 108,
    "home": 102,
    "end": 107,
    "delete": 111,
    "pageup": 104,
    "pagedown": 109,
    "f11": 87,
    "f12": 88,
}
for start, keys in [(2, "1234567890"), (16, "qwertyuiop"), (30, "asdfghjkl"), (44, "zxcvbnm")]:
    CODES.update({k: start + i for i, k in enumerate(keys)})
CODES.update({f"f{i}": 58 + i for i in range(1, 11)})


def _keys(args, _settings):
    keys = args["keys"].lower().split("+")
    if (
        not set(keys) <= CODES.keys()
        or len(set(keys)) != len(keys)
        or not set(keys[:-1]) <= {"ctrl", "alt", "shift", "super"}
    ):
        raise ValueError("Atajo no admitido.")
    desk.check_active(args["title"])
    if desk.x11():
        special = {
            "enter": "Return",
            "esc": "Escape",
            "backspace": "BackSpace",
            "pageup": "Prior",
            "pagedown": "Next",
        }
        desk.run("xdotool", "key", "+".join(special.get(k, k.capitalize()) for k in keys))
    else:
        desk.run(
            "ydotool", "key", *[f"{CODES[k]}:1" for k in keys], *[f"{CODES[k]}:0" for k in reversed(keys)]
        )
    return "Atajo enviado."


def _type(args, _settings):
    text = args["text"]
    if not text.isprintable() or len(text) > 1000:
        raise ValueError("Escribe una línea corta sin caracteres de control.")
    desk.check_active(args["title"])
    if desk.x11():
        desk.run("xdotool", "type", "--file", "-", stdin=text, timeout=25)
    elif desk.desktop() == "hyprland" and shutil.which("wtype"):
        desk.run("wtype", "-", stdin=text)
    else:
        if not text.isascii():
            raise ValueError("Este método solo admite ASCII. Usa edición de archivos para Unicode.")
        desk.run("ydotool", "type", "--file", "-", stdin=text, timeout=35)
    return "Texto enviado. Verifica el contenido antes de pulsar Enter."
