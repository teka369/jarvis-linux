from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass


def desktop() -> str:
    session = (os.getenv("XDG_CURRENT_DESKTOP") or os.getenv("DESKTOP_SESSION", "")).lower()
    if "hyprland" in session:
        return "hyprland"
    if "kde" in session or "plasma" in session:
        return "plasma"
    if os.getenv("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if os.getenv("KDE_FULL_SESSION"):
        return "plasma"
    return "unknown"


def x11():
    return os.getenv("XDG_SESSION_TYPE") == "x11" and not os.getenv("WAYLAND_DISPLAY")


def run(*args, timeout=5, stdin=None):
    if not shutil.which(args[0]):
        raise RuntimeError(f"Falta {args[0]} en esta sesión.")
    result = subprocess.run(list(args), capture_output=True, text=True, input=stdin, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{args[0]} falló ({result.returncode}): {result.stderr[:160]}")
    return result.stdout.strip()


def hypr(query):
    return json.loads(run("hyprctl", "-j", query))


def dispatch(lua, *legacy):
    ver = hypr("version")
    match = re.search(r"(\d+)\.(\d+)", ver.get("version") or ver.get("tag") or "")
    modern = match and tuple(map(int, match.groups())) >= (0, 55)
    if modern and tuple(map(int, match.groups())) == (0, 55):
        # The first Lua release used a positional window for close().
        lua = re.sub(
            r'^hl\.dsp\.window\.close\(\{window=("address:0x[0-9a-fA-F]+")\}\)$',
            r"hl.dsp.window.close(\1)",
            lua,
        )
    result = run("hyprctl", "dispatch", *([lua] if modern else legacy))
    if result.lower() != "ok":
        raise RuntimeError(result[:150] or "Hyprland no confirmó la operación.")


def active():
    if desktop() == "hyprland":
        win = hypr("activewindow")
        if win.get("address"):
            return win["address"], win["title"]
    elif desktop() == "plasma" or x11():
        tool = "xdotool" if x11() else "kdotool"
        wid = run(tool, "getactivewindow")
        if wid:
            return wid, run(tool, "getwindowname", wid)
    raise RuntimeError("No pude identificar la ventana activa.")


def windows():
    if desktop() == "hyprland":
        return [(w["address"], w["title"]) for w in hypr("clients") if w.get("mapped", True)]
    if desktop() == "plasma" or x11():
        tool = "xdotool" if x11() else "kdotool"
        ids = run(tool, "search", "--name", ".+").splitlines()[:64]
        result = []
        for wid in ids:
            try:
                result.append((wid, run(tool, "getwindowname", wid, timeout=2)))
            except RuntimeError:
                continue  # can close between search and lookup
        return result
    raise RuntimeError("Esta sesión no expone un controlador de ventanas compatible.")


def target(title):
    if not title.strip():
        raise ValueError("Indica una ventana concreta.")
    matches = [(wid, text) for wid, text in windows() if title.casefold() in text.casefold() or title == wid]
    exact = [m for m in matches if title.casefold() == m[1].casefold() or title == m[0]]
    matches = exact or matches
    if len(matches) != 1:
        raise ValueError(f"Hay {len(matches)} coincidencias. Usa list_windows y el identificador exacto.")
    return matches[0]


def check_active(title):
    wid, actual = active()
    if not title.strip() or not (title == wid or title.casefold() in actual.casefold()):
        raise ValueError("El foco no coincide con el destino. Revisa list_windows.")
    return wid


def window_action(title, close=False):
    wid, name = target(title) if title else active()
    if desktop() == "hyprland":
        if not re.fullmatch(r"0x[a-fA-F0-9]+", wid):
            raise ValueError("Identificador de Hyprland inválido.")
        address = "address:" + wid
        if close:
            dispatch(f'hl.dsp.window.close({{window="{address}"}})', "closewindow", address)
        else:
            dispatch(f'hl.dsp.focus({{window="{address}"}})', "focuswindow", address)
    else:
        run("xdotool" if x11() else "kdotool", "windowclose" if close else "windowactivate", wid)
    if close:
        return f"Solicité cerrar {name}. Puede haber un diálogo pendiente."
    for _ in range(6):
        time.sleep(0.08)
        if active()[0] == wid:
            return f"Foco verificado: {name} ({wid})"
    raise RuntimeError("El compositor no confirmó el foco.")


@dataclass(frozen=True)
class Monitor:
    name: str
    x: int
    y: int
    width: int
    height: int
    scale: float

    def contains(self, x, y):
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height

    def point(self, x, y, pixel_width, pixel_height):
        if not (0 <= x < pixel_width and 0 <= y < pixel_height):
            raise ValueError("El punto está fuera de la captura.")
        if abs(pixel_width * self.height - pixel_height * self.width) > max(pixel_width, pixel_height) * 2:
            raise ValueError("La proporción de la captura no corresponde al monitor.")
        return (
            self.x + int((x + 0.5) * self.width / pixel_width),
            self.y + int((y + 0.5) * self.height / pixel_height),
        )


def monitors():
    result = []
    if desktop() == "hyprland":
        for m in hypr("monitors"):
            w, h, scale = m["width"], m["height"], m["scale"]
            if m.get("transform", 0) % 2:
                w, h = h, w
            result.append(Monitor(m["name"], m["x"], m["y"], round(w / scale), round(h / scale), scale))
    elif desktop() == "plasma":
        for m in json.loads(run("kscreen-doctor", "-j"))["outputs"]:
            if not m["enabled"] or not m.get("connected", True):
                continue
            pos, scale = m["pos"], m["scale"]
            mode = next(v for v in m["modes"] if v["id"] == m["currentModeId"])["size"]
            w, h = mode["width"], mode["height"]
            if m.get("rotation", 1) in (2, 8):
                w, h = h, w
            result.append(Monitor(m["name"], pos["x"], pos["y"], round(w / scale), round(h / scale), scale))
    if not result:
        raise RuntimeError("No se pudo obtener la geometría de las pantallas.")
    return result


def cursor():
    if desktop() == "hyprland":
        pos = hypr("cursorpos")
        return int(pos["x"]), int(pos["y"])
    raw = run("xdotool" if x11() else "kdotool", "getmouselocation", "--shell")
    fields = dict(re.findall(r"([XY])=(-?\d+)", raw))
    return int(fields["X"]), int(fields["Y"])


def check_pointer(wid):
    if desktop() == "hyprland":
        window = hypr("activewindow")
        x, y = cursor()
        left, top = window["at"]
        w, h = window["size"]
        if window["address"] != wid or not (left <= x < left + w and top <= y < top + h):
            raise RuntimeError("El puntero no está sobre la ventana activa.")
    elif not x11():
        info = run("kdotool", "getmouselocation", "--shell")
        if f"WINDOW={wid}" not in info.splitlines():
            raise RuntimeError("El puntero no está sobre la ventana activa.")


def click(x, y, wid, button="left"):
    if not any(m.contains(x, y) for m in monitors()):
        raise ValueError("Punto fuera de los monitores.")
    if active()[0] != wid:
        raise RuntimeError("Cambió la ventana. Cancelé el clic.")
    if desktop() == "hyprland":
        dispatch(f"hl.dsp.cursor.move({{x={x},y={y}}})", "movecursor", str(x), str(y))
    elif x11():
        run("xdotool", "mousemove", "--sync", str(x), str(y))
    else:
        # KWin's coordinates are logical. Relative input can be accelerated,
        # so measure the actual result and converge instead of assuming it landed.
        for _ in range(6):
            cx, cy = cursor()
            dx, dy = x - cx, y - cy
            if dx == dy == 0:
                break
            if active()[0] != wid:
                raise RuntimeError("Cambió la ventana mientras movía el puntero.")
            run("ydotool", "mousemove", "--", str(dx), str(dy))
            time.sleep(0.055)
    time.sleep(0.09)
    check_pointer(wid)
    if active()[0] != wid or cursor() != (x, y):
        raise RuntimeError("El foco o el puntero no coincide. No hice clic.")
    if x11():
        run("xdotool", "click", {"left": "1", "right": "3", "middle": "2"}[button])
    else:
        run("ydotool", "click", {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}[button])
    return f"Clic {button} enviado en ({x}, {y}). Comprueba el efecto."
