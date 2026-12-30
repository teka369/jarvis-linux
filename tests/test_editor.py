from unittest.mock import Mock

import pytest

from jarvis.config import Settings
from jarvis.core.approval import reviewer
from jarvis.safety import SafetyError, assert_safe_command, assert_safe_path
from jarvis.tools import get_registry


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr("jarvis.safety.HOME", tmp_path)
    key = reviewer.set(lambda *args: True)
    yield lambda name, **args: get_registry().execute(name, args, Settings())
    reviewer.reset(key)


def test_precise_edit_and_goto(run, tmp_path, monkeypatch):
    path = tmp_path / "mi archivo.py"
    path.write_bytes(b"if 1:\r\n    old()\r\n# final")
    path.chmod(0o750)
    assert "2:     old()" in run("read_lines", path=path.name, line=2)
    assert "verificada" in run(
        "replace_line", path=path.name, line=2, expected="    old()", replacement="    new()"
    )
    assert path.read_bytes() == b"if 1:\r\n    new()\r\n# final"
    assert path.stat().st_mode & 0o777 == 0o750
    popen = Mock()
    monkeypatch.setattr("shutil.which", lambda name: name == "code")
    monkeypatch.setattr("subprocess.Popen", popen)
    run("open_editor", path=path.name, line=2, column=5, editor="code")
    assert popen.call_args.args[0] == ["code", "--goto", f"{path}:2:5"]


@pytest.mark.parametrize(
    "line,expected,new", [(0, "x", "z"), (2, "x", "z"), (1, "wrong", "z"), (1, "x", "a\nb"), (True, "x", "z")]
)
def test_invalid_edits_do_not_write(run, tmp_path, line, expected, new):
    file = tmp_path / "x"
    file.write_text("x\n")
    assert run("replace_line", path="x", line=line, expected=expected, replacement=new).startswith("Error")
    assert file.read_text() == "x\n"


def test_secrets_and_escape(run, tmp_path):
    (tmp_path / "escape").symlink_to(tmp_path.parent)
    for name in (".env", "doc/.env.test", ".ssh/id_rsa", "escape/a", "../outside", ""):
        with pytest.raises(SafetyError):
            assert_safe_path(name)
    with pytest.raises(SafetyError):
        assert_safe_command("/tmp/code --flag", Settings(allowed_bins=["code"]))
    assert run("open_editor", path="x", editor="sh").startswith("Error")


def test_no_copy_through_nested_symlink(run, tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("new")
    folder = tmp_path / "folder"
    folder.mkdir()
    keep = tmp_path / "keep"
    keep.write_text("old")
    (folder / src.name).symlink_to(keep)
    assert "Error" in run("copy_path", src=src.name, dst=folder.name)
    assert keep.read_text() == "old"
