import pytest

from jarvis import agent
from jarvis.config import Settings
from jarvis.core.approval import reviewer
from jarvis.tools import get_registry


@pytest.mark.parametrize(
    "greeting", ["Jarvis, hola", "Jarvis, ¿estás ahí?", "Hola Jarvis", "Jarvis, háblame", "JARVIS"]
)
def test_local_greeting(greeting):
    assert agent.contains_wake(greeting, Settings())
    assert "Aquí estoy" in agent.reply(greeting, Settings(llm_order=[]), [])


def test_word_boundaries():
    assert not agent.contains_wake("jarviscript", Settings())


def test_multi_step_replans_after_each_action(monkeypatch):
    actions = []
    requests = []

    def completion(messages, settings):
        requests.append(messages[-1]["content"])
        n = len(requests)
        if n == 4:
            return {"text": "Terminado"}
        return {
            "tools": [
                {"name": ["open_url", "focus_window", "activate_control"][n - 1], "arguments": {}},
                {"name": "should_never_run", "arguments": {}},
            ]
        }

    def execute(name, args, settings):
        actions.append(name)
        return f"observado {name}"

    monkeypatch.setattr(agent, "complete", completion)
    monkeypatch.setattr(agent, "execute_tool", execute)
    assert agent.reply("abre YouTube y pulsa el botón", Settings(), []) == "Terminado"
    assert actions == ["open_url", "focus_window", "activate_control"]
    assert "observado open_url" in requests[1]
    assert "observado focus_window" in requests[2]


def test_bounded_loop(monkeypatch):
    actions = []
    monkeypatch.setattr(agent, "complete", lambda *a: {"tools": [{"name": "abc", "arguments": {}}]})
    monkeypatch.setattr(agent, "execute_tool", lambda *a: actions.append(1) or "ok")
    assert "detuve" in agent.reply("prueba", Settings(max_steps=3), [])
    assert len(actions) == 3


def test_model_cannot_approve_delete(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.safety.HOME", tmp_path)
    target = tmp_path / "keep"
    target.touch()
    registry = get_registry()
    args = {"path": str(target)}
    s = Settings(auto_confirm=["DESTRUCTIVE"])
    for token in ("confirmed", "confirm"):
        assert "inesperados" in registry.execute("delete_path", {**args, token: True}, s)
    key = reviewer.set(lambda *a: False)
    try:
        monkeypatch.setattr(
            agent, "complete", lambda *a: {"tools": [{"name": "delete_path", "arguments": args}]}
        )
        assert "cancelada" in agent.reply("si existe déjalo, ok", s, [])
        assert target.is_file()
    finally:
        reviewer.reset(key)


def test_cancel_is_checked_after_inference(monkeypatch):
    from jarvis.core.approval import cancelled

    stopped = []

    def complete(*_):
        stopped.append(True)
        return {"tools": [{"name": "open_url", "arguments": {}}]}

    monkeypatch.setattr(agent, "complete", complete)
    monkeypatch.setattr(agent, "execute_tool", lambda *a: pytest.fail("should not run"))
    key = cancelled.set(lambda: bool(stopped))
    try:
        assert "detenida" in agent.reply("prueba", Settings(), [])
    finally:
        cancelled.reset(key)


@pytest.mark.parametrize(
    "args", [["text", "--silent", "Jarvis, ¿estás ahí?"], ["text", "Hola Jarvis", "--silent"]]
)
def test_cli_voice_flag_order(args, capsys):
    from jarvis.app import main

    assert main(args) == 0
    assert "Aquí estoy" in capsys.readouterr().out


def test_orchestrator_reads_changes_and_rechecks_real_file(monkeypatch, tmp_path):
    monkeypatch.setattr("jarvis.safety.HOME", tmp_path)
    path = tmp_path / "app.py"
    path.write_text("a=1\ndebug = True\n")
    changed = {"path": "app.py", "line": 2}
    requests = []

    def plan(messages, settings):
        requests.append(messages[-1]["content"])
        if len(requests) == 1:
            return {"tools": [{"name": "read_lines", "arguments": changed}]}
        if len(requests) == 2:
            assert "debug = True" in requests[-1]
            return {
                "tools": [
                    {
                        "name": "replace_line",
                        "arguments": {**changed, "expected": "debug = True", "replacement": "debug = False"},
                    }
                ]
            }
        if len(requests) == 3:
            assert "guardada y verificada" in requests[-1]
            return {"tools": [{"name": "read_lines", "arguments": changed}]}
        assert "debug = False" in requests[-1]
        return {"text": "Guardado"}

    monkeypatch.setattr(agent, "complete", plan)
    reviews = []
    key = reviewer.set(lambda name, args: reviews.append(name) or True)
    try:
        assert agent.reply("cambia la segunda línea", Settings(), []) == "Guardado"
        assert reviews == ["read_lines", "replace_line", "read_lines"]
        assert path.read_text() == "a=1\ndebug = False\n"
    finally:
        reviewer.reset(key)


@pytest.mark.parametrize(
    "text",
    [
        "Hola Jarvis, ¿puedes escucharme?",
        "hola jarvis puedes escucharme",
        "Jarvis ¿me puedes escuchar bien?",
        "¿Me oyes?",
        "Jarvis, ¿puedes oírme?",
    ],
)
def test_mic_check_is_local_and_source_aware(text):
    settings = Settings(llm_order=[])
    assert "Te escucho" in agent.reply(text, settings, [], voice=True)
    assert "escrito" in agent.reply(text, settings, [])
