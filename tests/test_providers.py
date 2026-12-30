import json
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from jarvis.config import Settings
from jarvis.providers import cli, llm, vision


@pytest.mark.parametrize(
    "provider,key",
    [
        ("openrouter", "openrouter_api_key"),
        ("openai", "openai_api_key"),
        ("xai", "xai_api_key"),
        ("ollama", ""),
        ("groq", "groq_api_key"),
        ("nvidia", "nvidia_api_key"),
    ],
)
def test_real_tool_payloads_no_network(provider, key, monkeypatch):
    s = Settings(llm_order=[provider])
    if key:
        setattr(s, key, "fake")
    response = Mock()
    response.json.return_value = {
        "choices": [{"message": {"tool_calls": [{"function": {"name": "list_windows", "arguments": "{}"}}]}}]
    }
    post = Mock(return_value=response)
    monkeypatch.setattr(httpx, "post", post)
    result = llm.complete([{"role": "user", "content": "test"}], s)
    assert result["tools"] == [{"name": "list_windows", "arguments": {}}]
    assert post.call_args.args[0] == llm.BASES[provider] + "/chat/completions"
    body = post.call_args.kwargs["json"]
    if provider == "openrouter":
        assert body["model"] == "openrouter/free"
    assert "confirmed" not in json.dumps(body["tools"])


def test_anthropic_tool_use(monkeypatch):
    resp = Mock()
    resp.json.return_value = {
        "content": [{"type": "tool_use", "name": "read_lines", "input": {"line": 3, "path": "a.py"}}]
    }
    post = Mock(return_value=resp)
    monkeypatch.setattr(httpx, "post", post)
    result = llm.complete(
        [{"role": "system", "content": "test"}, {"role": "user", "content": "a"}],
        Settings(llm_order=["anthropic"], anthropic_api_key="fake"),
    )
    assert result["tools"][0]["arguments"]["line"] == 3
    assert post.call_args.kwargs["json"]["tools"][0]["input_schema"]["type"] == "object"


def test_fallback_when_bad_tool_json(monkeypatch):
    def post(url, **kw):
        resp = Mock()
        msg = (
            {"tool_calls": [{"function": {"name": "close_window", "arguments": "{bad"}}]}
            if "groq" in url
            else {"content": "OK"}
        )
        resp.json.return_value = {"choices": [{"message": msg}]}
        return resp

    monkeypatch.setattr(httpx, "post", post)
    assert llm.complete([], Settings(llm_order=["groq", "ollama"], groq_api_key="x"))["provider"] == "ollama"


def test_secrets_do_not_leak(monkeypatch):
    secret = "dont-print-this"

    def fail(url, **kw):
        assert secret not in url
        assert kw["headers"]["x-goog-api-key"] == secret
        raise RuntimeError(secret)

    monkeypatch.setattr(httpx, "post", fail)
    s = Settings(llm_order=["gemini"], gemini_api_key=secret)
    with pytest.raises(llm.ProviderError) as error:
        llm.complete([], s)
    assert secret not in str(error.value) and secret not in repr(s)


def test_vision_respects_order(tmp_path, monkeypatch):
    image = tmp_path / "x.png"
    image.write_bytes(b"a" * 201)
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "Seen"}}]}
    monkeypatch.setattr(httpx, "post", post)
    s = Settings(vision_order=["openrouter"], openrouter_api_key="fake", groq_api_key="fake2")
    assert vision.describe_image(image, "test", s) == "Seen"
    assert "openrouter.ai" in post.call_args.args[0]
    assert post.call_count == 1


@pytest.mark.parametrize("name", ["codex", "grok-cli"])
def test_cli_clients_isolate_api_keys(monkeypatch, name):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "never")
    monkeypatch.setenv("XAI_API_KEY", "never")

    def run(cmd, **kw):
        assert "XAI_API_KEY" not in kw["env"] and "ANTHROPIC_API_KEY" not in kw["env"]
        data = json.dumps({"text": "ok", "tools": []})
        if name == "codex":
            assert "read-only" in cmd and "--ephemeral" in cmd
            Path(cmd[cmd.index("--output-last-message") + 1]).write_text(data)
        else:
            assert cmd[cmd.index("--tools") + 1] == "read_file"
            assert (Path(kw["cwd"]) / "request.json").stat().st_mode & 0o777 == 0o600
        return Mock(stdout=data)

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert llm.complete([], Settings(llm_order=[name]))["text"] == "ok"
