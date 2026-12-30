import json
from unittest.mock import Mock

import pytest

from jarvis.desktop import session as desk
from jarvis.tools.screen import locate


def test_detect_session_over_installed_tools(monkeypatch):
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "stale-value")
    assert desk.desktop() == "plasma"
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    assert desk.desktop() == "hyprland"


def test_hypr_rotated_fractional_negative_origin(monkeypatch):
    monkeypatch.setattr(desk, "desktop", lambda: "hyprland")
    monkeypatch.setattr(
        desk,
        "hypr",
        lambda query: [
            {"name": "DP-1", "x": -960, "y": 0, "width": 2560, "height": 1440, "scale": 1.5, "transform": 1}
        ],
    )
    m = desk.monitors()[0]
    assert (m.width, m.height) == (960, 1707)
    assert m.point(720, 1280, 1440, 2560) == (-480, 853)
    assert m.contains(-1, 1706) and not m.contains(0, 0)
    with pytest.raises(ValueError):
        m.point(0, 0, 2560, 1440)
    with pytest.raises(ValueError):
        m.point(1440, 20, 1440, 2560)


def test_plasma_logical_size(monkeypatch):
    monkeypatch.setattr(desk, "desktop", lambda: "plasma")
    output = {
        "enabled": True,
        "name": "HDMI",
        "scale": 1.25,
        "pos": {"x": 1920, "y": 0},
        "currentModeId": "1",
        "modes": [{"id": "1", "size": {"width": 2400, "height": 1350}}],
    }
    monkeypatch.setattr(desk, "run", lambda *args: json.dumps({"outputs": [{"enabled": False}, output]}))
    m = desk.monitors()[0]
    assert m.point(1200, 675, 2400, 1350) == (2880, 540)


@pytest.mark.parametrize("name", ["hyprland", "plasma"])
@pytest.mark.parametrize("state", ["ok", "wrong_point", "new_focus", "wrong_window"])
def test_guarded_click(monkeypatch, name, state):
    monkeypatch.setattr(desk, "desktop", lambda: name)
    monkeypatch.setattr(desk, "x11", lambda: False)
    monkeypatch.setattr(desk, "monitors", lambda: [desk.Monitor("M", 0, 0, 1000, 800, 1)])
    monkeypatch.setattr(desk.time, "sleep", lambda *a: None)
    run = Mock(return_value="X=42\nY=76\nWINDOW=" + ("other" if state == "wrong_window" else "0xaa"))
    monkeypatch.setattr(desk, "run", run)
    monkeypatch.setattr(desk, "dispatch", Mock())
    monkeypatch.setattr(
        desk,
        "hypr",
        lambda query: {
            "address": "0xaa",
            "at": [70 if state == "wrong_window" else 0, 0],
            "size": [600, 480],
        },
    )
    active = Mock(side_effect=[("0xaa", "A")] + [("other" if state == "new_focus" else "0xaa", "A")] * 10)
    monkeypatch.setattr(desk, "active", active)
    monkeypatch.setattr(desk, "cursor", lambda: (42 if state != "wrong_point" else 40, 76))
    if state == "ok":
        assert "enviado" in desk.click(42, 76, "0xaa")
        assert run.call_args.args == ("ydotool", "click", "0xC0")
    else:
        with pytest.raises(RuntimeError):
            desk.click(42, 76, "0xaa")
        assert not any("click" in call.args for call in run.call_args_list)


def test_no_ambiguous_window_or_fallback(monkeypatch):
    monkeypatch.setattr(desk, "windows", lambda: [("1", "Editor - A"), ("2", "Editor - B")])
    assert desk.target("2")[1] == "Editor - B"
    for title in ("Editor", "absent", " "):
        with pytest.raises(ValueError):
            desk.target(title)


def test_lua_and_legacy(monkeypatch):
    run = Mock(return_value="ok")
    monkeypatch.setattr(desk, "run", run)
    for version, expected in [("0.56.1", ("lua",)), ("v0.54.0", ("legacy", "args"))]:
        monkeypatch.setattr(desk, "hypr", lambda *a: {"version": version})
        desk.dispatch("lua", "legacy", "args")
        assert run.call_args.args == ("hyprctl", "dispatch", *expected)


def test_no_guessing_visual_coordinates():
    assert locate('{"unique":true,"box":[400,400,600,600]}', 1920, 1080) == (960, 540)
    for raw in (
        "{}",
        "not json",
        '{"unique":false,"box":[0,0,10,10]}',
        '{"unique":true,"box":[0,0,1000,1000]}',
        '{"unique":true,"box":[99,10,1,1]}',
        '{"unique":true,"box":[-1,0,5,5]}',
    ):
        with pytest.raises(ValueError):
            locate(raw, 1920, 1080)


def test_plasma_compensates_cursor_acceleration(monkeypatch):
    monkeypatch.setattr(desk, "desktop", lambda: "plasma")
    monkeypatch.setattr(desk, "x11", lambda: False)
    monkeypatch.setattr(desk, "active", lambda: ("a", "browser"))
    monkeypatch.setattr(desk, "monitors", lambda: [desk.Monitor("M", -800, 0, 800, 600, 1.25)])
    monkeypatch.setattr(desk.time, "sleep", lambda *a: None)
    monkeypatch.setattr(
        desk, "cursor", Mock(side_effect=[(-720, 300), (-239, 199), (-240, 200), (-240, 200)])
    )
    run = Mock(return_value="WINDOW=a")
    monkeypatch.setattr(desk, "run", run)
    desk.click(-240, 200, "a")
    assert run.call_args_list[0].args == ("ydotool", "mousemove", "--", "480", "-100")
    assert run.call_args_list[1].args == ("ydotool", "mousemove", "--", "-1", "1")
    assert run.call_args.args == ("ydotool", "click", "0xC0")


def test_same_title_changed_during_approval(monkeypatch):
    from jarvis.config import Settings
    from jarvis.core.approval import reviewer
    from jarvis.tools import get_registry

    monkeypatch.setattr(desk, "active", Mock(side_effect=[("0x1", "YouTube"), ("0x2", "YouTube")]))
    key = reviewer.set(lambda *a: True)
    try:
        result = get_registry().execute("send_keys", {"title": "YouTube", "keys": "enter"}, Settings())
        assert "Cambió la ventana" in result
    finally:
        reviewer.reset(key)
