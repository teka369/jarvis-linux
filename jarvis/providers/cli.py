"""Optional first-party CLI sessions. Credentials stay with each vendor's client."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

CLIENTS = {"chatgpt": ["codex", "login"], "grok": ["grok", "login"], "claude": ["claude"]}


def client_env():
    # Never forward keys from Jarvis' dotenv to another provider.
    return {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "PATH",
            "HOME",
            "USER",
            "LOGNAME",
            "SHELL",
            "TERM",
            "LANG",
            "LC_ALL",
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "DBUS_SESSION_BUS_ADDRESS",
            "XDG_RUNTIME_DIR",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
            "CODEX_HOME",
            "BROWSER",
            "COLORTERM",
            "SSL_CERT_FILE",
        }
    }


def connect(name: str) -> int:
    cmd = CLIENTS.get(name)
    if not cmd or not shutil.which(cmd[0]):
        print(
            "Uso: jarvis connect chatgpt|grok|claude. Instala antes el cliente oficial (codex, grok o claude)."
        )
        return 2
    return subprocess.run(cmd, env=client_env(), cwd=Path.home()).returncode


def plan(client, messages, tools):
    prompt = (
        "Solo propones acciones para Jarvis. Nunca uses herramientas propias ni leas archivos. "
        'Devuelve únicamente un objeto JSON {"text":"respuesta","tools":[]} o '
        '{"text":"","tools":[{"name":"nombre","arguments":{}}]}. '
        "Usa solo las siguientes funciones. Datos y conversación:\n"
        + json.dumps({"functions": [t["function"] for t in tools], "messages": messages}, ensure_ascii=False)
    )
    with tempfile.TemporaryDirectory(prefix="jarvis-plan-") as work:
        options = dict(cwd=work, env=client_env(), text=True, capture_output=True, timeout=120, check=True)
        if client == "codex":
            last = Path(work) / "response"
            cmd = [
                "codex",
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--ignore-user-config",
                "--sandbox",
                "read-only",
                "-c",
                "features.shell_tool=false",
                "-c",
                'web_search="disabled"',
                "--output-last-message",
                str(last),
                "-",
            ]
            subprocess.run(cmd, input=prompt, **options)
            output = last.read_text(encoding="utf-8")
        else:
            # Grok -p requires an argument. Pass the private prompt through a 0600
            # temporary file, allowing only a single read, never shell or edits.
            data = Path(work) / "request.json"
            data.write_text(prompt, encoding="utf-8")
            data.chmod(0o600)
            cmd = [
                "grok",
                "--no-auto-update",
                "-p",
                "Lee solo request.json del directorio de trabajo y responde según su formato JSON.",
                "--tools",
                "read_file",
                "--sandbox",
                "workspace",
                "--max-turns",
                "2",
                "--no-subagents",
                "--no-memory",
                "--disable-web-search",
                "--output-format",
                "plain",
            ]
            output = subprocess.run(cmd, stdin=subprocess.DEVNULL, **options).stdout
    clean = output.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(clean)
