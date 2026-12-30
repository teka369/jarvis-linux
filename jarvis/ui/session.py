from __future__ import annotations

import json
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QVBoxLayout

from ..agent import contains_wake, reply
from ..audio import record_utterance, speak
from ..config import load_settings
from ..core.approval import cancelled, reviewer
from ..core.events import BUS
from ..core.events import AvatarState as State
from ..core.log import log
from ..desktop.appearance import detect
from ..desktop.integration import GENERATED, sync
from ..providers.local import activation, load_model
from ..providers.stt import transcribe
from .ipc import Server
from .overlay import Overlay


class Session(QObject):
    review_requested = Signal(object)
    resume_overlay = Signal()
    failed = Signal(str)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.history = []
        self.busy = threading.Lock()
        self.mic = threading.Lock()
        self.abort = threading.Event()
        self.shutdown = threading.Event()
        self.stop_audio = threading.Event()
        self.pause_wake = threading.Event()
        self.wake_thread = None
        self.server = Server(self.command)
        self.review_requested.connect(self.review_dialog)
        self.failed.connect(self.show_error)
        self.resume_overlay.connect(self.resume)

    def start(self, initial):
        self.win = Overlay(self.settings, self.trigger, self.submit, self.quit, self.cancel, self.toggle_wake)
        self.win.reset_history = lambda: self.history.clear()
        self.win.summon()
        if initial == "preview":
            self.win.demo = True
            self.win.listen = self.win.send = self.win.toggle_wake = lambda *args: None
            self.demo = QTimer(self)
            self.demo.timeout.connect(self.preview)
            self.demo.start(90)
        else:
            self.server.start()
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.server.poll)
            self.timer.start(55)
            if initial == "trigger":
                self.trigger()
            if self.settings.wake_enabled or initial == "listen":
                self.toggle_wake()
            threading.Thread(target=self.watch, daemon=True).start()
        try:
            return QApplication.instance().exec()
        finally:
            self.shutdown.set()
            self.pause_wake.set()
            self.cancel()
            if initial != "preview":
                self.server.close()
            self.win.renderer.close()

    def preview(self):
        now = time.monotonic()
        BUS.set_state([State.IDLE, State.LISTENING, State.THINKING, State.SPEAKING][int(now / 3) % 4])
        BUS.set_energy(0.26 + (0.42 if int(now * 4) % 2 else 0))
        BUS.caption = "Modo de demostración"

    def watch(self):
        last = None
        while not self.shutdown.is_set():
            try:
                current = detect(self.settings)
                if current != last:
                    if (GENERATED / ".managed.json").is_file():
                        sync(current, "apply")
                    self.win.appearance_ready.emit(current)
                    last = current
            except Exception as exc:
                log("APPEARANCE", kind=type(exc).__name__)
            self.shutdown.wait(12)

    def command(self, cmd, _data):
        if cmd in {"trigger", "listen", "once"}:
            self.trigger()
        elif cmd == "ptt-start":
            self.submit(held=True)
        elif cmd == "ptt-stop":
            self.stop_audio.set()
        elif cmd == "hide":
            self.win.conceal()
        elif cmd == "show":
            self.win.summon()
        elif cmd == "cancel":
            self.cancel()
        elif cmd == "wake" and not BUS.wake_active:
            self.toggle_wake()
        elif cmd == "quit":
            self.quit()

    def cancel(self):
        self.abort.set()
        self.stop_audio.set()
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, QDialog):
            dialog.reject()

    def quit(self):
        self.shutdown.set()
        self.cancel()
        QApplication.instance().quit()

    def trigger(self):
        if BUS.state == State.LISTENING and self.busy.locked():
            self.stop_audio.set()
        else:
            self.submit()

    def show_error(self, message):
        BUS.caption = message
        BUS.set_state(State.ERROR)
        self.win.summon()

    def resume(self):
        self.win.suspend(False)

    def submit(self, text=None, held=False, *, voice=False):
        if not self.busy.acquire(blocking=False):
            return
        self.pause_wake.set()
        self.abort.clear()
        self.stop_audio.clear()
        self.win.wake_up.emit()
        threading.Thread(target=self.turn, args=(text, held, voice or text is None), daemon=True).start()

    def turn(self, text, held, voice):
        reviewer.set(self.review)
        cancelled.set(self.abort.is_set)
        try:
            if text is None:
                BUS.caption = ""
                BUS.set_state(State.LISTENING)
                with tempfile.TemporaryDirectory() as tmp:
                    wav = Path(tmp) / "turn.wav"
                    with self.mic:
                        record_utterance(self.settings, wav, primed=True, stop=self.stop_audio, held=held)
                    if not wav.stat().st_size or self.abort.is_set():
                        BUS.caption = "No detecté voz."
                        return
                    BUS.set_state(State.THINKING)
                    text = transcribe(wav, self.settings)
            if not text.strip() or self.abort.is_set():
                return
            BUS.caption = text
            spoken = reply(text, self.settings, self.history, voice=voice)
            if self.abort.is_set():
                return
            self.history = [
                *self.history[-6:],
                {"role": "user", "content": text},
                {"role": "assistant", "content": spoken},
            ]
            self.resume_overlay.emit()
            BUS.caption = spoken
            BUS.set_state(State.SPEAKING)
            try:
                speak(spoken, self.settings)
            except Exception as exc:
                log("TTS", kind=type(exc).__name__)
                BUS.caption = spoken + "  ·  Audio no disponible"
        except Exception as exc:
            log("TURN", kind=type(exc).__name__)
            self.failed.emit(str(exc)[:260])
        finally:
            BUS.set_energy(0)
            if self.abort.is_set():
                BUS.caption = "Tarea detenida."
            if BUS.state != State.ERROR:
                BUS.set_state(State.IDLE)
            self.resume_overlay.emit()
            self.busy.release()
            self.pause_wake.clear()

    def toggle_wake(self):
        if BUS.wake_active:
            BUS.wake_active = False
            self.pause_wake.set()
            return
        BUS.wake_active = True
        if not self.busy.locked():
            self.pause_wake.clear()
        if self.wake_thread is None or not self.wake_thread.is_alive():
            self.wake_thread = threading.Thread(target=self.wake_loop, daemon=True)
            self.wake_thread.start()

    def wake_loop(self):
        try:
            load_model(self.settings.vosk_model)
            while not self.shutdown.is_set():
                if not BUS.wake_active or self.busy.locked() or self.pause_wake.is_set():
                    self.shutdown.wait(0.2)
                    continue
                with tempfile.TemporaryDirectory() as tmp:
                    wav = Path(tmp) / "wake.wav"
                    with self.mic:
                        record_utterance(self.settings, wav, stop=self.pause_wake)
                    if self.pause_wake.is_set() or not wav.stat().st_size:
                        continue
                    # The activation gate is local. Online dictation is opt-in.
                    try:
                        words = activation(wav, self.settings)
                    except json.JSONDecodeError:
                        log("WAKE", kind="InvalidResult")
                        self.failed.emit("No pude interpretar esa frase. Sigo escuchando.")
                        self.shutdown.wait(0.5)
                        continue
                    if (
                        BUS.wake_active
                        and not self.pause_wake.is_set()
                        and contains_wake(words, self.settings)
                    ):
                        self.submit(words, voice=True)
        except Exception as exc:
            BUS.wake_active = False
            self.failed.emit(f"Activación local: {str(exc)[:180]}")

    def review(self, name, args):
        request = [name, args, threading.Event(), False]
        self.review_requested.emit(request)
        while not request[2].wait(0.15):
            if self.abort.is_set() or self.shutdown.is_set():
                return False
        # Wait for the compositor to restore the previous focus.
        time.sleep(0.28)
        return request[3] and not self.abort.is_set()

    def review_dialog(self, req):
        if self.abort.is_set():
            req[2].set()
            return
        name, args = req[:2]
        self.win.suspend(True)
        try:
            dialog = QDialog()
            dialog.setWindowTitle("Jarvis · Permiso para una acción")
            dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
            dialog.setMinimumWidth(420)
            bg, ink, accent = self.win.colors()
            dialog.setStyleSheet(
                f"QDialog, QLabel {{ background-color:{bg.name()}; color:{ink.name()}; }}"
                f"QPlainTextEdit {{ color:{ink.name()}; background:{bg.name()}; padding:8px; border:1px solid {accent.name()}; border-radius:8px; }}"
                "QPushButton { padding: 8px 16px; }"
            )
            layout = QVBoxLayout(dialog)
            title = QLabel()
            title.setTextFormat(Qt.TextFormat.PlainText)
            title.setText("Autorizar una vez  ·  " + name.replace("_", " "))
            layout.addWidget(title)
            if name in {"screenshot", "look_camera", "visual_click"}:
                layout.addWidget(QLabel("Se enviará una imagen a los proveedores de visión configurados."))
            if name == "confirm_click":
                pix = QPixmap(args["_preview"]).scaled(336, 216)
                painter = QPainter(pix)
                painter.setPen(QPen(QColor("#ff2459"), 3))
                painter.drawEllipse(156, 96, 24, 24)
                painter.end()
                region = QLabel()
                region.setPixmap(pix)
                layout.addWidget(region)
            details = QPlainTextEdit()
            details.setReadOnly(True)
            details.setPlainText(
                json.dumps({k: v for k, v in args.items() if k != "_preview"}, ensure_ascii=False, indent=2)
            )
            layout.addWidget(details)
            info = QLabel("Los resultados pueden compartirse con el modelo configurado.")
            layout.addWidget(info)
            buttons = QDialogButtonBox()
            deny = buttons.addButton("Cancelar", QDialogButtonBox.ButtonRole.RejectRole)
            allow = buttons.addButton("Autorizar", QDialogButtonBox.ButtonRole.AcceptRole)
            deny.setDefault(True)
            allow.setAutoDefault(False)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addWidget(buttons)
            timeout = QTimer(dialog)
            timeout.setSingleShot(True)
            timeout.timeout.connect(dialog.reject)
            timeout.start(60000)
            req[3] = dialog.exec() == QDialog.DialogCode.Accepted
            dialog.deleteLater()
        finally:
            req[2].set()


def run_ui(initial="ui", settings=None):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("Jarvis")
    app.setDesktopFileName("jarvis")
    app.setQuitOnLastWindowClosed(False)
    return Session(settings or load_settings()).start(initial)
