import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QMenu

from jarvis.config import Settings
from jarvis.core.events import BUS
from jarvis.core.events import AvatarState as State
from jarvis.ui.overlay import Overlay
from jarvis.ui.session import Session


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    application.setQuitOnLastWindowClosed(False)
    yield application
    application.processEvents()


@pytest.fixture
def session(app, tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.ui.overlay.POS_FILE", tmp_path / "prefs.json")
    monkeypatch.setattr("jarvis.ui.overlay.place", lambda *a: None)
    BUS.set_state(State.IDLE)
    instance = Session(Settings(tts_engine="off", hide_after=0))
    win = Overlay(
        instance.settings,
        instance.trigger,
        instance.submit,
        instance.quit,
        instance.cancel,
        instance.toggle_wake,
    )
    instance.win = win
    win.summon()
    yield instance
    win.timer.stop()
    win.hide()
    win.renderer.close()
    win.deleteLater()
    app.processEvents()
    BUS.caption = ""
    BUS.set_state(State.IDLE)


def test_overlay_and_menu(session, app):
    win = session.win
    win._shown = time.monotonic() - 1
    for state in State:
        if state == State.HIDDEN:
            continue
        BUS.set_state(state)
        win.tick()
        app.processEvents()
        assert not win.grab().isNull()
    BUS.set_state(State.IDLE)
    menu = QMenu()
    win.providers_menu(menu)
    assert len(menu.actions()) == 2
    order = win.settings.llm_order.copy()
    win.select_provider("ollama")
    assert win.settings.llm_order == ["ollama"]
    win.select_provider("")
    assert win.settings.llm_order == order
    win.conceal()
    win.tick()
    assert not win.isVisible()


@pytest.mark.parametrize("accept", [False, True])
def test_review_dialog_is_local_and_plain_text(session, app, accept):
    req = ["replace_line", {"expected": "1", "replacement": "<b>2</b>"}, threading.Event(), False]

    def choose():
        dlg = app.activeModalWidget()
        if isinstance(dlg, QDialog):
            dlg.accept() if accept else dlg.reject()

    QTimer.singleShot(100, choose)
    session.review_dialog(req)
    assert req[2].is_set()
    assert req[3] is accept
    assert not session.win.isVisible()


def test_real_worker_rejects_action_then_resumes(session, app, monkeypatch):
    from jarvis.tools import get_registry

    spawn = []
    monkeypatch.setattr(get_registry().get("open_url"), "handler", lambda *a, **kwargs: spawn.append(a))

    def deny():
        dialog = app.activeModalWidget()
        if dialog:
            dialog.reject()

    timer = QTimer(session)
    timer.timeout.connect(deny)
    timer.start(40)
    session.submit("Jarvis, abre YouTube")
    end = time.monotonic() + 6
    while session.busy.locked() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    timer.stop()
    app.processEvents()
    assert not spawn
    assert not session.busy.locked()
    assert "cancelada" in BUS.caption
    assert session.win.isVisible()
