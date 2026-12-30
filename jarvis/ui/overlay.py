from __future__ import annotations

import json
import math
import shutil
import subprocess
import threading
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QWidget

from ..core.events import BUS
from ..core.events import AvatarState as State
from ..core.log import log
from ..desktop.appearance import detect
from ..desktop.integration import TITLE, place
from ..providers.cli import CLIENTS, client_env
from .avatar.engine import AvatarEngine
from .avatar.worker import Renderer

POS_FILE = Path.home() / ".config" / "jarvis-linux" / "avatar.json"
LABEL = {
    State.IDLE: "En espera",
    State.LISTENING: "Te escucho",
    State.THINKING: "Pensando",
    State.EXECUTING: "Trabajando",
    State.SEARCHING: "Buscando",
    State.SPEAKING: "Hablando",
    State.ERROR: "Revisar",
    State.HIDDEN: "",
}
NO_PEN, NO_BRUSH = Qt.PenStyle.NoPen, Qt.BrushStyle.NoBrush


def alpha(color, opacity):
    c = QColor(color)
    c.setAlpha(max(0, min(255, int(opacity))))
    return c


def settings_file():
    try:
        value = json.loads(POS_FILE.read_text())
        if isinstance(value, dict):
            return value
    except (OSError, ValueError):
        pass
    return {}


class Overlay(QWidget):
    appearance_ready = Signal(object)
    wake_up = Signal()

    def __init__(self, settings, listen, send, quit_app, cancel, toggle_wake):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setWindowTitle(TITLE)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setAccessibleName("Jarvis · Asistente de escritorio")
        self.settings, self.listen, self.send, self.quit_app = settings, listen, send, quit_app
        self.cancel, self.toggle_wake = cancel, toggle_wake
        self.profile = detect(settings)
        self.default_order = settings.llm_order.copy()
        self.reset_history = lambda: None
        self.demo = False
        prefs = settings_file()
        self.pinned = bool(prefs.get("pin", True))
        self.galaxy = prefs.get("renderer") == "galaxy"
        self.width_hint = int(prefs.get("size", 332))
        self.engine = AvatarEngine(92)
        self.renderer = Renderer()
        self._last = None
        self._changed = self._shown = self._time = time.monotonic()
        self._energy = self._phase = 0.0
        self._over = ""
        self._blocked = False
        self._manual = False
        self._placing = False
        self._dialog = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(32)
        self.appearance_ready.connect(self.apply_profile)
        self.wake_up.connect(self.summon)
        self.position()
        self.setToolTip("Micrófono · Clic derecho para opciones · Rueda para ajustar tamaño")

    def save(self):
        POS_FILE.parent.mkdir(parents=True, exist_ok=True)
        POS_FILE.write_text(
            json.dumps(
                {"pin": self.pinned, "size": self.width_hint, "renderer": "galaxy" if self.galaxy else "3d"}
            )
        )

    def apply_profile(self, profile):
        if self.profile != profile:
            self.profile = profile
            self.position()

    def position(self):
        screen = self.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry()
        self.width_hint = min(max(self.width_hint, 260), math.floor(area.height() * 0.77), 510, area.width())
        self.setFixedSize(self.width_hint, round(self.width_hint * 1.2))
        p = self.profile
        gap = p.gap
        # Qt already subtracts compositor work areas where available.
        if p.side == p.bar and area == screen.geometry():
            gap += p.thickness
        x = area.x() + gap if p.side == "left" else area.right() - self.width() - gap + 1
        y = area.y() + (area.height() - self.height()) // 2
        self.move(x, y)
        if not self.isVisible() or self._placing:
            return
        self._placing = True

        def anchor():
            try:
                place(p, x, y, self.pinned)
            except Exception as exc:
                log("PLACEMENT", kind=type(exc).__name__)
            finally:
                self._placing = False

        threading.Thread(target=anchor, daemon=True).start()

    def summon(self):
        self._manual = False
        if BUS.state == State.HIDDEN:
            BUS.set_state(State.IDLE)
        self._changed = time.monotonic()
        if not self._blocked and not self.isVisible():
            self._shown = self._changed
            self.show()
            QTimer.singleShot(180, self.position)

    def conceal(self):
        self._manual = True
        self.hide()

    def suspend(self, blocked):
        self._blocked = blocked
        if blocked:
            self.hide()
        elif not self._manual:
            self.summon()

    def colors(self):
        p = self.profile
        surface = QColor(p.surface)
        dark = surface.lightnessF() < 0.53
        ink = QColor("#f4f9ff" if dark else "#121c28")
        accent = QColor("#ff8b81" if BUS.state == State.ERROR else p.accent)
        if abs(accent.lightnessF() - surface.lightnessF()) < 0.225:
            accent = accent.lighter(170) if dark else accent.darker(165)
            if abs(accent.lightnessF() - surface.lightnessF()) < 0.18:
                accent = QColor("#66ebde" if dark else "#096579")
        return surface, ink, accent

    def tick(self):
        now = time.monotonic()
        state = BUS.state
        if state != self._last:
            self._last, self._changed = state, now
        dt = min(0.15, now - self._time)
        self._time = now
        if state == State.HIDDEN or self._blocked or self._manual or self._dialog:
            self.timer.setInterval(110)
            return
        if (
            state in (State.IDLE, State.ERROR)
            and self.settings.hide_after
            and now - self._changed > self.settings.hide_after
        ):
            self.hide()
            self.timer.setInterval(140)
            return
        if not self.isVisible():
            self.summon()
        interval = 60 if state == State.IDLE else 33
        self.timer.setInterval(max(interval, 85) if self.renderer.software else interval)
        self._energy += (BUS.energy - self._energy) * min(1.0, dt * 11)
        self._phase += dt
        if self.profile.motion:
            self.engine.tick(state, self._energy, dt)
        if not self.galaxy:
            _, _, accent = self.colors()
            self.renderer.submit(
                self._phase if self.profile.motion else 0,
                state,
                round(self._energy, 2) if self.profile.motion else 0,
                accent.getRgbF()[:3],
                self.profile.side,
                self.profile.motion,
            )
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHints(
                QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
            )
            scale = self.width() / 330
            painter.scale(scale, scale)
            progress = min(1.0, (time.monotonic() - self._shown) / 0.34) if self.profile.motion else 1.0
            entry = (1 - progress) ** 3
            painter.setOpacity(1 - entry)
            painter.translate(entry * (24 if self.profile.side == "right" else -24), 14 * entry)
            bg, ink, accent = self.colors()
            t = self._phase if self.profile.motion else 0
            self.portrait(painter, t, accent)
            self.dock(painter, t, bg, ink, accent)
        finally:
            painter.end()

    def portrait(self, p, t, accent):
        p.setPen(NO_PEN)
        aura = QRadialGradient(165, 147, 151)
        aura.setColorAt(0, alpha(accent, 80))
        aura.setColorAt(0.65, alpha(accent, 31))
        aura.setColorAt(1, alpha(accent, 0))
        p.setBrush(aura)
        p.drawEllipse(QPointF(165, 147), 151, 151)
        for star in self.engine.stars:
            x, y = 26 + star.x * 278, 28 + star.y * 231
            p.setBrush(alpha(accent, 100 + 65 * math.sin(star.twinkle)))
            p.drawEllipse(QPointF(x, y), star.size * 0.72, star.size * 0.72)
        for i in range(3):
            w = 108 + 38 * i + 6 * math.sin(t + i)
            h = 16 + i * 6
            r = QRectF(165 - w / 2, 272 - h / 2, w, h)
            p.setBrush(NO_BRUSH)
            p.setPen(QPen(alpha(accent, 110 - 30 * i), 1.2))
            p.drawEllipse(r)
            p.setPen(QPen(alpha(accent, 215 - 22 * i), 1.8))
            p.drawArc(r, int((t * 80 + 135 * i) * 16), 61 * 16)
        light = QRadialGradient(165, 268, 50)
        light.setColorAt(0, alpha(accent, 190))
        light.setColorAt(1, alpha(accent, 0))
        p.setBrush(light)
        p.setPen(NO_PEN)
        p.save()
        p.translate(0, 213.8)
        p.scale(1, 0.20)
        p.drawEllipse(QPointF(165, 268), 49, 48)
        p.restore()
        if self.renderer.frame and not self.galaxy:
            pixels, size = self.renderer.frame
            frame = QImage(pixels, size, size, QImage.Format.Format_RGBA8888)
            p.drawImage(QRectF(-1, -21, 332, 332), frame)
        else:
            for dot in self.engine.particles:
                a = dot.angle + dot.arm * 1.5
                r = dot.radius * (1 + self._energy * 0.14)
                p.setBrush(alpha(accent, dot.z * 230))
                p.drawEllipse(
                    QPointF(165 + r * math.cos(a), 140 + r * math.sin(a) * 0.78), dot.size, dot.size
                )
            for i in range(3):
                p.save()
                p.translate(165, 140)
                p.rotate(t * 25 + i * 60)
                p.setPen(QPen(alpha(accent, 182), 1.1))
                p.setBrush(NO_BRUSH)
                p.drawEllipse(QPointF(0, 0), 105, 42)
                p.restore()
            orb = QRadialGradient(165, 140, 67)
            for stop, color in [(0, QColor("white")), (0.23, accent), (1, alpha(accent, 0))]:
                orb.setColorAt(stop, color)
            p.setBrush(orb)
            p.drawEllipse(QPointF(165, 140), 68, 68)

    def dock(self, p, t, bg, ink, accent):
        def text(x, y, w, h, s, size, weight, color, align=Qt.AlignmentFlag.AlignLeft):
            f = QFont(self.profile.font)
            f.setPixelSize(size)
            f.setWeight(weight)
            p.setFont(f)
            p.setPen(color)
            p.drawText(
                QRectF(x, y, w, h),
                align | Qt.AlignmentFlag.AlignVCenter,
                p.fontMetrics().elidedText(s, Qt.TextElideMode.ElideRight, int(w)),
            )

        radius = self.profile.radius
        p.setPen(NO_PEN)
        for i in range(8, 0, -1):
            p.setBrush(QColor(0, 5, 15, 6 + i))
            p.drawRoundedRect(QRectF(13 - i, 294 - i * 0.3, 304 + i * 2, 88 + i), radius + i, radius + i)
        tint = QLinearGradient(12, 290, 312, 385)
        tint.setColorAt(0, alpha(bg, 252))
        tint.setColorAt(1, alpha(bg, 242))
        p.setBrush(tint)
        p.setPen(QPen(alpha(accent, 105), 1))
        p.drawRoundedRect(QRectF(13, 291, 304, 90), radius, radius)
        p.setPen(NO_PEN)
        p.setBrush(accent)
        p.drawEllipse(QPointF(34, 313), 3.3, 3.3)
        text(44, 301, 130, 23, "J A R V I S", 12, QFont.Weight.Bold, ink)
        label = "Por voz" if BUS.state == State.IDLE and BUS.wake_active else LABEL[BUS.state]
        text(147, 301, 104, 23, label, 12, QFont.Weight.Medium, accent, Qt.AlignmentFlag.AlignRight)
        p.setPen(QPen(alpha(ink, 38), 0.8))
        p.drawLine(QPointF(29, 332), QPointF(300, 332))
        p.setPen(NO_PEN)
        for i in range(3):
            p.setBrush(ink if self._over == "menu" else alpha(ink, 158))
            p.drawEllipse(QPointF(277 + 6 * i, 313), 1.65, 1.65)
        if BUS.state == State.LISTENING:
            p.setPen(QPen(accent, 2.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for j in range(35):
                h = 1.2 + (0.08 + self._energy) * abs(math.sin(t * 4 + j * 0.45) * math.cos(j * 0.17)) * 13
                p.drawLine(QPointF(32 + 4.6 * j, 356 - h), QPointF(32 + 4.6 * j, 356 + h))
        else:
            caption = " ".join(BUS.caption.split()) or "¿En qué te ayudo?"
            text(30, 340, 172, 32, caption, 13, QFont.Weight.Medium, ink)
        p.setBrush(alpha(ink, 35 if self._over == "text" else 16))
        p.setPen(NO_PEN)
        p.drawRoundedRect(QRectF(209, 340, 39, 32), 11, 11)
        p.setPen(QPen(ink, 1.35))
        p.setBrush(NO_BRUSH)
        p.drawRoundedRect(QRectF(220, 350, 17, 12), 2, 2)
        for i in range(4):
            for j in range(2):
                p.drawPoint(QPointF(223 + i * 3.7, 353 + j * 2.7))
        p.drawLine(QPointF(225, 359), QPointF(232, 359))
        p.setPen(NO_PEN)
        p.setBrush(accent.lighter(113) if self._over == "mic" else accent)
        p.drawRoundedRect(QRectF(256, 340, 45, 32), 11, 11)
        contrast = QColor("#091521" if accent.lightnessF() > 0.48 else "#ffffff")
        if BUS.state in (State.IDLE, State.ERROR, State.HIDDEN):
            p.setPen(QPen(contrast, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(NO_BRUSH)
            p.drawRoundedRect(QRectF(275.5, 347.4, 6, 11), 3, 3)
            p.drawArc(QRectF(272.3, 349, 12.4, 12.4), 180 * 16, 180 * 16)
            p.drawLine(QPointF(278.5, 362), QPointF(278.5, 365))
        else:
            p.setBrush(contrast)
            p.drawRoundedRect(QRectF(273, 350.5, 11, 11), 3, 3)

    def _hit(self, event):
        pos = event.position() * (330 / self.width())
        if QRectF(254, 337, 50, 40).contains(pos):
            return "mic"
        if QRectF(203, 337, 48, 40).contains(pos):
            return "text"
        if QRectF(255, 295, 52, 34).contains(pos):
            return "menu"
        if QRectF(22, 336, 180, 42).contains(pos):
            return "caption"
        return ""

    def mouseMoveEvent(self, event):
        self._over = self._hit(event)
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._over else Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event):
        hit = self._hit(event)
        if event.button() == Qt.MouseButton.RightButton or hit == "menu":
            self.menu(event.globalPosition().toPoint())
        elif hit == "mic":
            if BUS.state in (State.THINKING, State.EXECUTING, State.SEARCHING, State.SPEAKING):
                self.cancel()
            else:
                self.listen()
        elif hit == "text":
            self.ask()
        elif hit == "caption" and BUS.caption:
            self.details()
        elif self.windowHandle():
            self.windowHandle().startSystemMove()

    def details(self):
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox()
        box.setWindowTitle("Jarvis")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(BUS.caption)
        self._dialog = True
        box.exec()
        self._dialog = False
        self.summon()

    def ask(self):
        self._dialog = True
        text, ok = QInputDialog.getText(None, "Jarvis", "¿Qué necesitas?")
        self._dialog = False
        self.summon()
        if ok and text.strip():
            self.send(text)

    def mouseDoubleClickEvent(self, event):
        if not self._hit(event):
            self.listen()

    def wheelEvent(self, event):
        self.width_hint += 20 if event.angleDelta().y() > 0 else -20
        self.position()
        self.save()

    def select_provider(self, key):
        if BUS.state not in (State.IDLE, State.ERROR):
            return
        self.settings.llm_order = [key] if key else self.default_order.copy()
        self.reset_history()
        BUS.caption = "Modelo · " + (key or "automático")
        self.summon()

    def launch_client(self, name):
        term = next((t for t in ("konsole", "kitty", "alacritty", "xterm") if shutil.which(t)), None)
        if not term:
            BUS.caption = "Usa jarvis connect " + name + " desde tu terminal."
        else:
            subprocess.Popen([term, "-e", *CLIENTS[name]], cwd=Path.home(), env=client_env())
            BUS.caption = "Sesión en terminal · " + name

    def providers_menu(self, menu):
        choices = menu.addMenu("Modelo de esta sesión")
        choices.setEnabled(BUS.state in (State.IDLE, State.ERROR))
        names = {
            "": "Orden de config.yaml",
            "openrouter": "OpenRouter",
            "ollama": "Ollama local",
            "codex": "ChatGPT · Codex",
            "grok-cli": "Grok Build",
            "groq": "Groq",
            "gemini": "Gemini",
            "nvidia": "NVIDIA",
            "openai": "OpenAI API",
            "anthropic": "Claude API",
            "xai": "Grok API",
        }
        for key, label in names.items():
            exists = True
            if key in {"codex", "grok-cli"}:
                exists = bool(shutil.which("codex" if key == "codex" else "grok"))
            elif key not in ("", "ollama"):
                exists = bool(getattr(self.settings, key + "_api_key"))
            if key and hasattr(self.settings, key + "_llm_model"):
                label += " · " + getattr(self.settings, key + "_llm_model")
            action = choices.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.settings.llm_order == ([key] if key else self.default_order))
            action.setEnabled(exists)
            action.triggered.connect(lambda checked=False, k=key: self.select_provider(k))
        clients = menu.addMenu("Abrir cliente oficial")
        for name, cmd in CLIENTS.items():
            action = clients.addAction(
                {
                    "chatgpt": "Iniciar sesión con Codex",
                    "grok": "Iniciar sesión con Grok",
                    "claude": "Abrir Claude Code en terminal",
                }[name]
            )
            action.setEnabled(bool(shutil.which(cmd[0])))
            action.triggered.connect(lambda checked=False, k=name: self.launch_client(k))

    def menu(self, pos):
        menu = QMenu(self)
        bg, ink, accent = self.colors()
        menu.setStyleSheet(
            f"QMenu {{ background: {bg.name()}; color: {ink.name()}; padding: 6px; border: 1px solid {accent.name()}; }}"
            "QMenu::item { padding: 7px 22px; border-radius: 5px; }"
            f"QMenu::item:selected {{ background: {accent.name()}; color: {bg.name()}; }}"
            "QMenu::item:disabled { color: #858994; }"
        )
        menu.addAction("Hablar", self.listen)
        menu.addAction("Escribir…", self.ask)
        menu.addAction("Leer respuesta completa", self.details)
        menu.addAction(
            "Desactivar escucha local" if BUS.wake_active else "Activar escucha local", self.toggle_wake
        )
        if not self.demo:
            self.providers_menu(menu)
        menu.addSeparator()
        switch = menu.addAction("Usar robot 3D" if self.galaxy else "Usar galaxia")
        pin = menu.addAction("Solo este escritorio" if self.pinned else "Todos los escritorios")
        menu.addAction("Ocultar", self.conceal)
        menu.addAction("Salir", self.quit_app)
        self._dialog = True
        chosen = menu.exec(pos)
        self._dialog = False
        self._changed = time.monotonic()
        menu.deleteLater()
        if chosen is switch:
            self.galaxy = not self.galaxy
        elif chosen is pin:
            self.pinned = not self.pinned
            self.position()
        self.save()
