"""Read selected styling attributes only. Never evaluate scripts from a desktop theme."""

from __future__ import annotations

import configparser
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import json5

from .session import desktop

DEFAULT = "#56e6d7"


@dataclass(frozen=True)
class Appearance:
    environment: str = "unknown"
    accent: str = DEFAULT
    surface: str = "#101925"
    font: str = "Inter"
    radius: int = 20
    gap: int = 18
    side: str = "right"
    bar: str = ""
    thickness: int = 0
    motion: bool = True
    sources: tuple[str, ...] = ()
    integrations: tuple[str, ...] = ()


class Sources:
    def __init__(self, root):
        self.root = root.resolve()
        self.seen = set()
        self.names = []
        self.remaining = 1_000_000

    def read(self, path, depth=0):
        try:
            file = path.resolve()
            if (
                file in self.seen
                or depth > 6
                or len(self.seen) >= 48
                or not (file.is_relative_to(self.root) or file.is_relative_to(Path.home()))
                or not file.is_file()
                or file.stat().st_size > min(200_000, self.remaining)
                or any(
                    p in {".ssh", ".gnupg", ".aws", ".codex", "jarvis-linux"} or p.startswith(".env")
                    for p in file.parts
                )
            ):
                return ""
            self.seen.add(file)
            content = file.read_text(encoding="utf8", errors="ignore")
        except (OSError, RuntimeError):
            return ""
        self.remaining -= len(content)
        self.names.append(path.name)
        return content

    def linked(self, path, depth=0):
        content = self.read(path, depth)
        included = []
        # Static includes in CSS, Rasi, Hyprlang and Lua only.
        pattern = (
            r"""(?m)^\s*(?:@(?:import|theme)\s+(?:url\()?|source\s*=\s*|"""
            r"""(?:dofile|require)\s*\(?\s*)["']?([^"';\s()]+)"""
        )
        for ref in re.findall(pattern, content)[:24]:
            ref = ref.replace("$HOME", str(Path.home())).replace("$XDG_CONFIG_HOME", str(self.root))
            if path.suffix == ".lua" and not ref.endswith(".lua"):
                ref = ref.replace(".", "/") + ".lua"
            if path.suffix == ".rasi" and not ref.endswith(".rasi"):
                ref += ".rasi"
            if (
                not ref.endswith((".conf", ".css", ".rasi", ".lua"))
                or "$" in ref
                or "~" in ref
                and not ref.startswith("~/")
            ):
                continue
            other = path.parent / Path(ref).expanduser()
            if "*" in other.name and other.parent.resolve().is_relative_to(self.root):
                for file in sorted(other.parent.glob(other.name))[:16]:
                    included.append(self.linked(file, depth + 1))
            else:
                included.append(self.linked(other, depth + 1))
        return "\n".join([*included, content])


def _last(text, pattern, default=""):
    matches = re.findall(pattern, text, re.I | re.M)
    return matches[-1] if matches else default


def _color(value, default):
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value.lower()
    match = re.fullmatch(r"(\d{1,3}),\s*(\d{1,3}),\s*(\d{1,3})(?:,\d+)?", value)
    if match and max(map(int, match.groups())) <= 255:
        return "#" + "".join(f"{int(x):02x}" for x in match.groups())
    return default


def _bar(src, path, depth=0):
    raw = src.read(path, depth)
    if not raw:
        return {}
    try:
        data = json5.loads(raw)
        if isinstance(data, list):
            data = data[0] if data else {}
        if not isinstance(data, dict):
            return {}
        links = data.get("include", [])
        for item in ([links] if isinstance(links, str) else links)[:10]:
            if not isinstance(item, str):
                continue
            other = path.parent / Path(item).expanduser()
            if other.suffix in (".json", ".jsonc") or other.name == "config":
                data = {**_bar(src, other, depth + 1), **data}
        return data
    except (ValueError, TypeError, RecursionError, RuntimeError):
        return {}


def _ini(source):
    config = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        config.read_string(source)
    except configparser.Error:
        pass
    return config


def detect(settings, root=None, session=None):
    root = Path(root or os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
    src = Sources(root)
    env = session or desktop()
    accent, bg, font, radius, gap = DEFAULT, "#101925", "Inter", 20, 18
    bar, thickness, motion = "", 0, not settings.reduced_motion
    if env == "plasma":
        kde = _ini(src.read(root / "kdeglobals"))

        def get(group, key):
            return kde.get(group, key, fallback="")

        accent = _color(
            get("General", "AccentColor"), _color(get("Colors:Selection", "BackgroundNormal"), accent)
        )
        bg = _color(get("Colors:Window", "BackgroundNormal"), bg)
        font = get("General", "font").split(",")[0] or font
        motion &= get("KDE", "AnimationDurationFactor") not in ("0", "0.0")
        panels = _ini(src.read(root / "plasma-org.kde.plasma.desktop-appletsrc"))
        for sec in panels.sections():
            if panels.get(sec, "plugin", fallback="") == "org.kde.panel":
                bar = {"3": "top", "4": "bottom", "5": "left", "6": "right"}.get(
                    panels.get(sec, "location", fallback=""), ""
                )
                break
        shell = src.read(root / "plasmashellrc")
        thickness = int(_last(shell, r"^thickness=(\d{1,3})$", "40")) if bar else 0
        radius = int(_last(src.read(root / "kwinrc"), r"^CornerRadius=(\d{1,2})$", "16"))
    else:
        hypr = src.linked(root / "hypr/hyprland.lua") or src.linked(root / "hypr/hyprland.conf")
        waybar = _bar(src, root / "waybar/config.jsonc") or _bar(src, root / "waybar/config")
        css = src.linked(root / "waybar/style.css")
        rofi = src.linked(root / "rofi/config.rasi")
        styles = rofi + "\n" + css
        bar = str(waybar.get("position", "top")) if waybar else ""
        if bar not in {"top", "bottom", "left", "right"}:
            bar = ""
        measure = waybar.get("width" if bar in ("left", "right") else "height", 36)
        thickness = measure if bar and type(measure) is int else 0
        border = _last(hypr, r"""active_border["'\]]*\s*=\s*["']?(?:rgba?\(|0x(?:ff)?|#)([0-9a-f]{6})""")
        accent = _color(
            _last(styles, r"(?:accent|primary|selected|sapphire|blue)[\s:]+(#[a-f0-9]{6})"),
            _color("#" + border, accent),
        )
        bg = _color(_last(styles, r"(?:background(?:-color)?|base|bg)[\s:]+(#[a-f0-9]{6})"), bg)
        font = _last(styles, r"""font(?:-family)?\s*:\s*["']?([^"';,\n]+)""", font)
        font = re.sub(r"\s+\d+(?:px|pt)?$", "", font.strip())
        radius = int(
            _last(hypr, r"rounding\s*=\s*(\d{1,2})", _last(styles, r"border-radius:\s*(\d{1,2})px", "20"))
        )
        gap = int(_last(hypr, r"gaps_out\s*=\s*(\d{1,3})", "18"))
        motion &= not re.search(r"animations\s*(?:=\s*)?\{[^}]*enabled\s*=\s*(false|0|no|off)\b", hypr, re.I)
    if not re.fullmatch(r"[\w .+-]{1,65}", font):
        font = "Inter"
    side = settings.side if settings.side in ("left", "right") else ("left" if bar == "right" else "right")
    integrations = tuple(
        tool
        for tool in (
            "waybar",
            "rofi",
            "wofi",
            "fuzzel",
            "quickshell",
            "plasmashell",
            "hyprctl",
            "kdotool",
            "grim",
            "spectacle",
            "wtype",
            "ydotool",
            "code",
            "codium",
            "kate",
            "cursor",
            "firefox",
            "chromium",
        )
        if shutil.which(tool)
    )
    return Appearance(
        env,
        accent,
        bg,
        font,
        min(radius, 32),
        max(6, min(gap, 60)),
        side,
        bar,
        max(0, min(thickness, 180)),
        motion,
        tuple(src.names),
        integrations,
    )
