import pytest

from jarvis.config import Settings
from jarvis.desktop.appearance import Appearance, detect
from jarvis.desktop.integration import render, sync
from jarvis.ui import ipc


def write(root, name, value):
    file = root / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(value)


def test_hyprland_with_linked_dotfiles(tmp_path):
    write(tmp_path, "hypr/hyprland.conf", "source = look.conf\nexec-once = do-not-run\n")
    write(tmp_path, "hypr/look.conf", "rounding = 12\ngaps_out = 11\nanimations {\nenabled = false\n}\n")
    write(tmp_path, "waybar/config.jsonc", '{// comment\n "include":"panel.jsonc", "width":42,}')
    write(tmp_path, "waybar/panel.jsonc", '{"position":"right"}')
    write(
        tmp_path, "waybar/style.css", '@import url("colors.css");\n* {font-family: "Fira Sans", sans-serif;}'
    )
    write(
        tmp_path,
        "waybar/colors.css",
        '@import "style.css";\n@define-color accent #fb7399;\n@define-color base #181823;',
    )
    write(tmp_path, "rofi/config.rasi", '@theme "custom"\n')
    write(tmp_path, "rofi/custom.rasi", "accent: #0000ff;")
    p = detect(Settings(), tmp_path, "hyprland")
    assert (p.radius, p.gap, p.side, p.motion) == (12, 11, "left", False)
    assert (p.surface, p.accent, p.font, p.bar, p.thickness) == (
        "#181823",
        "#fb7399",
        "Fira Sans",
        "right",
        42,
    )
    assert "custom.rasi" in p.sources
    assert "do-not-run" not in str(render(p))
    write(tmp_path, "waybar/colors.css", "@define-color accent #ca2233;")
    assert detect(Settings(), tmp_path, "hyprland").accent == "#ca2233"


def test_lua_sources_and_css_fallback(tmp_path):
    write(tmp_path, "hypr/hyprland.lua", 'require("theme.colors")')
    write(tmp_path, "hypr/theme/colors.lua", 'active_border = "rgba(67a2cfff)",\nrounding = 0')
    write(tmp_path, "waybar/config", "{incomplete")
    p = detect(Settings(), tmp_path, "hyprland")
    assert (p.accent, p.radius) == ("#67a2cf", 0)
    assert "hl.window_rule" in render(p)["hyprland.lua"]


def test_kde_real_colors_panel(tmp_path):
    write(
        tmp_path,
        "kdeglobals",
        "[General]\nfont=Noto Sans,10,-1\n[Colors:Window]\nBackgroundNormal=20,30,40\n"
        "[Colors:Selection]\nBackgroundNormal=50,150,211\n[KDE]\nAnimationDurationFactor=0\n",
    )
    write(
        tmp_path,
        "plasma-org.kde.plasma.desktop-appletsrc",
        "[Containments][1]\nplugin=org.kde.panel\nlocation=6\n",
    )
    write(tmp_path, "plasmashellrc", "[PlasmaViews][Panel 1]\nthickness=51")
    p = detect(Settings(), tmp_path, "plasma")
    assert p.font == "Noto Sans" and p.surface == "#141e28" and p.accent == "#3296d3"
    assert not p.motion and p.thickness == 51 and p.side == "left"


def test_generated_files_preserve_user_changes(tmp_path):
    root = tmp_path / "my-files"
    p = Appearance()
    assert sync(p, "preview", root)
    assert not root.exists()
    assert sync(p, "apply", root)
    assert not sync(p, "apply", root)
    custom = root / "plasma.js"
    custom.write_text("a custom user preference")
    other = tmp_path / "outside"
    other.write_text("user")
    (root / "hyprland.lua").unlink()
    (root / "hyprland.lua").symlink_to(other)
    sync(Appearance(gap=30), "apply", root)
    sync(p, "remove", root)
    assert custom.read_text() == "a custom user preference"
    assert other.read_text() == "user"
    assert not (root / "waybar.css").exists()
    assert not (root / ".managed.json").exists()


def test_ipc_is_private_exclusive_and_bounded(tmp_path, monkeypatch):
    path = tmp_path / "ipc/ui.fifo"
    monkeypatch.setattr(ipc, "PIPE", path)
    commands = []
    server = ipc.Server(lambda cmd, _: commands.append(cmd))
    assert not ipc.is_running()
    server.start()
    try:
        assert path.stat().st_mode & 0o777 == 0o600
        with pytest.raises(BlockingIOError):
            ipc.Server(print).start()
        assert ipc.send("trigger")
        assert not ipc.send("approve")
        assert not ipc.send("trigger\nquit")
        assert ipc.send("cancel")
        server.poll()
        assert commands == ["trigger", "cancel"]
    finally:
        server.close()
    assert not path.exists()
