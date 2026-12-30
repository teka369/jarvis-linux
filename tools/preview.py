"""Capture three real overlay states for the README. Run as python -m tools.preview."""

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication

from jarvis.config import Settings
from jarvis.core.events import BUS
from jarvis.core.events import AvatarState as State
from jarvis.desktop.appearance import Appearance
from jarvis.ui.overlay import Overlay


def capture():
    app = QApplication.instance() or QApplication([])
    win = Overlay(Settings(hide_after=0), *[lambda *args: None] * 5)
    win.galaxy = False
    win.width_hint = 330
    win.position()
    win.timer.stop()
    win._shown = time.monotonic() - 1
    image = QImage(1110, 454, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    backdrop = QLinearGradient(120, 0, 1000, 430)
    backdrop.setColorAt(0, QColor("#0d2331"))
    backdrop.setColorAt(0.5, QColor("#10121e"))
    backdrop.setColorAt(1, QColor("#1d1930"))
    painter.fillRect(image.rect(), backdrop)
    cases = [
        (State.IDLE, Appearance(), 0.0, 0.8, "¿En qué te ayudo?"),
        (State.LISTENING, Appearance(accent="#96b7ff", surface="#18203b", radius=12), 0.83, 2.25, ""),
        (
            State.SPEAKING,
            Appearance(accent="#bb90ff", surface="#271e39", radius=26, side="left"),
            0.49,
            1.6,
            "Aquí estoy, Juan.",
        ),
    ]
    try:
        for i, (state, profile, energy, t, caption) in enumerate(cases):
            BUS.set_state(state)
            BUS.caption = caption
            win.profile, win._phase, win._energy = profile, t, energy
            win.renderer.submit(t, state, energy, win.colors()[-1].getRgbF()[:3], profile.side, True)
            limit = time.monotonic() + 15
            while win.renderer.busy and not win.renderer.failed and time.monotonic() < limit:
                time.sleep(0.02)
            if win.renderer.failed or win.renderer.busy:
                raise RuntimeError("No se pudo renderizar el modelo con EGL.")
            painter.drawPixmap(20 + 370 * i, 27, win.grab())
    finally:
        painter.end()
        win.renderer.close()
        app.quit()
    if not image.save(str(Path("docs") / "preview.webp"), "WEBP", 95):
        raise RuntimeError("Falta el codificador Qt WebP.")


if __name__ == "__main__":
    capture()
