from __future__ import annotations

from typing import Any, Iterable

from ..config import Settings
from ..core.approval import Declined, approve, cancelled
from ..core.log import log
from ..core.permissions import Capability, evaluate
from .base import Tool


def validate(tool: Tool, args: dict):
    fields = tool.parameters["properties"]
    if not isinstance(args, dict) or not set(args) <= set(fields):
        raise ValueError("Parámetros inesperados")
    if not set(tool.parameters.get("required", ())) <= set(args):
        raise ValueError("Faltan parámetros obligatorios")
    for k, val in args.items():
        spec = fields[k]
        if type(val) is not {"string": str, "integer": int, "boolean": bool}[spec["type"]]:
            raise ValueError(f"Tipo incorrecto: {k}")
        if "enum" in spec and val not in spec["enum"]:
            raise ValueError(f"Opción inválida: {k}")


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def register_all(self, tools: Iterable[Tool]) -> None:
        for tool in tools:
            self.register(tool)

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def openai_tools(self) -> list[dict[str, Any]]:
        return [t.openai_schema() for t in self._tools.values()]

    def execute(self, name: str, arguments: dict[str, Any], settings: Settings) -> str:
        tool = self._tools.get(name)
        if not tool:
            return f"Herramienta desconocida: {name}"
        try:
            validate(tool, arguments)
            if name in {"remember", "recall"} and not settings.memory_enabled:
                return "PERMISO_DENEGADO: La memoria está desactivada."
            decision = evaluate(
                tool.capabilities,
                camera_enabled=settings.camera_enabled,
                allow_shell=settings.allow_shell,
                confirmed=False,
                auto_confirm=[],
            )
            if not decision.allowed and not decision.needs_confirmation:
                return f"PERMISO_DENEGADO: {decision.reason}"
            if cancelled.get()():
                raise Declined
            controlled = Capability.CONTROL in tool.capabilities
            bound_window = None
            if controlled and name not in {"focus_window", "close_window"}:
                from ..desktop.session import check_active

                bound_window = check_active(arguments["title"])
            # No arguments from a model can grant a capability. Sensitive actions
            # remain interactive even with legacy auto_confirm configurations.
            if (
                decision.needs_confirmation
                or set(tool.capabilities).intersection(
                    {Capability.WRITE, Capability.CAMERA, Capability.SENSITIVE, Capability.CONTROL}
                )
                or name
                in {
                    "run_command",
                    "close_app",
                    "open_app",
                    "open_editor",
                    "read_file",
                    "list_dir",
                    "find_files",
                    "screenshot",
                    "web_search",
                    "open_url",
                }
            ):
                approve(name, arguments)
            if bound_window is not None and check_active(arguments["title"]) != bound_window:
                raise RuntimeError("Cambió la ventana durante la autorización.")
            log("TOOL_CALL", tool=name)
            result = tool.handler(arguments, settings)
        except Declined:
            return "PERMISO_DENEGADO: Acción cancelada o sin aprobación local."
        except Exception as exc:
            log("ERROR", tool=name, kind=type(exc).__name__)
            return f"Error en {name}: {str(exc)[:300]}"
        log("RESULT", tool=name, length=len(result))
        return result
