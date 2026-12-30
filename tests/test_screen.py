import pytest

pytest.importorskip("PySide6.QtGui")
from PySide6.QtGui import QImage

from jarvis.config import Settings
from jarvis.desktop import session as desk
from jarvis.tools import screen


@pytest.mark.parametrize("changed", [True, False])
def test_visual_click_checks_pixels_and_approval(monkeypatch, changed):
    m = desk.Monitor("DP-1", -960, 0, 960, 540, 2)
    monkeypatch.setattr(desk, "monitors", lambda: [m])
    monkeypatch.setattr(desk, "active", lambda: ("0x23", "YouTube"))
    monkeypatch.setattr(screen, "describe_image", lambda *a: '{"unique":true,"box":[450,450,550,550]}')
    captures, clicks, reviewed = [], [], []

    def capture(path, monitor):
        assert monitor == m
        img = QImage(1920, 1080, QImage.Format.Format_RGB32)
        img.fill(0xFF224466 if changed and captures else 0xFF000022)
        assert img.save(str(path))
        captures.append(path)

    def approve(name, args):
        assert name == "confirm_click" and args["x"] == -480
        assert not QImage(args["_preview"]).isNull()
        reviewed.append(name)

    monkeypatch.setattr(screen, "capture", capture)
    monkeypatch.setattr(screen, "approve", approve)
    monkeypatch.setattr(desk, "click", lambda *a: clicks.append(a))
    if changed:
        with pytest.raises(RuntimeError):
            screen.visual_click({"title": "YouTube", "target": "Buscar"}, Settings())
        assert not clicks
    else:
        screen.visual_click({"title": "YouTube", "target": "Buscar"}, Settings())
        assert clicks == [(-480, 270, "0x23")]
    assert reviewed == ["confirm_click"]
    assert len(captures) == 2 and not any(f.exists() for f in captures)
