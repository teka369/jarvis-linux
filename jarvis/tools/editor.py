"""Line-oriented edits to saved text. Editor buffers are not manipulated with keystrokes."""

from __future__ import annotations

import os
import stat
import tempfile

from ..core.permissions import Capability
from ..safety import assert_safe_path
from .base import Tool


def editor_tools():
    fields = {"path": {"type": "string"}, "line": {"type": "integer"}}
    return [
        Tool(
            "read_lines",
            "Lee hasta 40 líneas numeradas de un archivo UTF-8. line empieza en 1.",
            {"type": "object", "properties": fields, "required": ["path", "line"]},
            [Capability.READ, Capability.SENSITIVE],
            read_lines,
        ),
        Tool(
            "replace_line",
            "Sustituye una línea guardada solo si coincide con expected, sin número ni salto. Conserva sangría explícita.",
            {
                "type": "object",
                "properties": {
                    **fields,
                    "expected": {"type": "string"},
                    "replacement": {"type": "string"},
                },
                "required": ["path", "line", "expected", "replacement"],
            },
            [Capability.WRITE],
            replace_line,
        ),
    ]


def _load(args):
    path = assert_safe_path(args["path"])
    if not path.is_file() or path.stat().st_size > 4_000_000:
        raise ValueError("Se requiere un archivo normal de hasta 4 MB.")
    raw = path.read_bytes()
    if b"\x00" in raw:
        raise ValueError("Archivo binario.")
    lines = raw.decode("utf-8").splitlines(keepends=True)
    index = args["line"] - 1
    if not 0 <= index < len(lines):
        raise ValueError(f"La línea está fuera del archivo ({len(lines)} líneas).")
    return path, raw, lines, index


def read_lines(args, _settings):
    _, _, lines, index = _load(args)
    return "".join(f"{n}: {line}" for n, line in enumerate(lines[index : index + 40], index + 1))[:8192]


def replace_line(args, _settings):
    path, raw, lines, index = _load(args)
    original = lines[index].rstrip("\r\n")
    if original != args["expected"]:
        raise ValueError("La línea cambió. Vuelve a leer el archivo antes de editar.")
    new = args["replacement"]
    if any(x in new for x in ("\n", "\r", "\x00")) or len(new.splitlines()) > 1:
        raise ValueError("Se admite una sola línea.")
    lines[index] = new + lines[index][len(original) :]
    updated = "".join(lines).encode("utf-8")
    mode = stat.S_IMODE(path.stat().st_mode) & 0o777
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = out.name
        try:
            out.write(updated)
            out.flush()
            os.fsync(out.fileno())
            os.fchmod(out.fileno(), mode)
            if path.read_bytes() != raw:
                raise ValueError("El archivo cambió durante la edición.")
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
    if path.read_bytes() != updated:
        raise ValueError("No pude verificar la escritura.")
    return f"Línea {index + 1} guardada y verificada en {path}."
