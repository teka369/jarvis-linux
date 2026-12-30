"""Generate only Jarvis-owned integration files. Never execute arbitrary theme code."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import asdict

from ..config import HOME_CFG
from . import session

GENERATED = HOME_CFG / "generated"
TITLE = "Jarvis · Companion"


def render(profile):
    gap = profile.gap
    x = str(gap) if profile.side == "left" else f"monitor_w-window_w-{gap}"
    y = "(monitor_h-window_h)/2"
    return {
        "appearance.json": json.dumps(asdict(profile), ensure_ascii=False, indent=2) + "\n",
        "hyprland.lua": (
            "-- Jarvis · Hyprland Lua\n"
            'hl.window_rule({ match = { initial_title = "^Jarvis · Companion$" },\n'
            "  float = true, pin = true, no_initial_focus = true, no_follow_mouse = true,\n"
            f'  border_size = 0, no_shadow = true, no_blur = true, move = {{"{x}", "{y}"}} }})\n'
            'hl.bind("SUPER + SHIFT + J", hl.dsp.exec_cmd("$HOME/.local/bin/jarvis trigger"))\n'
        ),
        "hyprland.conf": (
            "# Jarvis · Hyprland 0.53–0.54\n"
            "windowrule = match:initial_title ^Jarvis · Companion$, float on, pin on, no_initial_focus on, "
            f"border_size 0, no_shadow on, no_blur on, move {x} {y}\n"
            "bind = SUPER SHIFT, J, exec, $HOME/.local/bin/jarvis trigger\n"
        ),
        "waybar.jsonc": json.dumps(
            {
                "custom/jarvis": {
                    "format": "◈  Jarvis",
                    "tooltip": True,
                    "on-click": "$HOME/.local/bin/jarvis trigger",
                    "on-click-right": "$HOME/.local/bin/jarvis hide",
                }
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        "waybar.css": f"#custom-jarvis {{ color: {profile.accent}; padding: 0 10px; border-radius: {profile.radius}px; }}\n",
        "jarvis.rasi": f"* {{ jarvis-accent: {profile.accent}; }}\nelement selected {{ background-color: @jarvis-accent; }}\n",
        "plasma.js": (
            "// Opcional para la consola de scripting de KWin 6.\n"
            "function jarvis(w) {\n"
            '    if (w.caption !== "Jarvis · Companion") return;\n'
            "    w.keepAbove = true; w.desktops = []; w.skipTaskbar = true; w.skipPager = true;\n"
            "    const a = workspace.clientArea(KWin.PlacementArea, w);\n"
            "    const r = w.frameGeometry;\n"
            + (
                f"    r.x = a.x + {gap};\n"
                if profile.side == "left"
                else f"    r.x = a.x + a.width - r.width - {gap};\n"
            )
            + "    r.y = a.y + (a.height - r.height) / 2; w.frameGeometry = r;\n"
            "}\nworkspace.windowList().forEach(jarvis);\nworkspace.windowAdded.connect(jarvis);\n"
        ),
    }


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _atomic(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content.encode("utf-8"))
    os.replace(temp.name, path)


def sync(profile, mode="preview", folder=None):
    root = folder or GENERATED
    manifest = root / ".managed.json"
    pending = render(profile)
    if root.is_symlink() or manifest.is_symlink():
        raise ValueError("Directorio de integración no válido.")
    if mode != "preview":
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
    known = json.loads(manifest.read_text()) if manifest.is_file() else {}
    if not isinstance(known, dict):
        raise ValueError("Manifiesto de integración dañado.")
    report = {}
    for name, content in pending.items():
        path = root / name
        if path.is_symlink() or (
            path.exists()
            and (
                not path.is_file()
                or path.stat().st_size > 100_000
                or _hash(path.read_bytes()) != known.get(name)
            )
        ):
            report[name] = "personalizado, conservado"
            continue
        if mode == "remove":
            if name in known:
                path.unlink(missing_ok=True)
                known.pop(name)
                report[name] = "retirado"
        elif not path.exists() or known.get(name) != _hash(content.encode()):
            report[name] = "actualizar" if path.exists() else "crear"
            if mode == "apply":
                _atomic(path, content)
                known[name] = _hash(content.encode())
    if mode == "remove" and not known:
        manifest.unlink(missing_ok=True)
    elif mode != "preview" and report:
        _atomic(manifest, json.dumps(known))
    return report


def place(profile, x, y, pinned):
    # Only move the exact process and title we own. A different window with
    # the same caption must not be moved.
    if profile.environment == "plasma" and not session.x11():
        session.run(
            "kdotool",
            "search",
            "--all",
            "--pid",
            str(os.getpid()),
            "--name",
            f"^{TITLE}$",
            "windowstate",
            "--add",
            "above",
            "--add",
            "skip_taskbar",
            "--add",
            "skip_pager",
            "set_desktop_for_window",
            "all" if pinned else "current_desktop",
            "windowmove",
            str(x),
            str(y),
        )
    elif profile.environment == "hyprland":
        for w in session.hypr("clients"):
            if w.get("pid") != os.getpid() or w.get("title") != TITLE:
                continue
            import re

            if not re.fullmatch("0x[0-9a-fA-F]+", w["address"]):
                return
            address = "address:" + w["address"]
            if not w.get("floating"):
                session.dispatch(
                    f'hl.dsp.window.float({{window="{address}", action="enable"}})', "setfloating", address
                )
            if bool(w.get("pinned")) != pinned:
                session.dispatch(f'hl.dsp.window.pin({{window="{address}"}})', "pin", address)
            session.dispatch(
                f'hl.dsp.window.move({{window="{address}",x={x},y={y},relative=false}})',
                "movewindowpixel",
                f"exact {x} {y},address:{w['address']}",
            )
            return
