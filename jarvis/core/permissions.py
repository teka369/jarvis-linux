from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Capability(str, Enum):
    READ = "READ"
    WRITE = "WRITE"
    EXECUTE = "EXECUTE"
    NETWORK = "NETWORK"
    CAMERA = "CAMERA"
    SENSITIVE = "SENSITIVE"
    CONTROL = "CONTROL"
    MICROPHONE = "MICROPHONE"
    SYSTEM = "SYSTEM"
    DESTRUCTIVE = "DESTRUCTIVE"


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    needs_confirmation: bool
    reason: str


def evaluate(
    capabilities: list[Capability],
    *,
    camera_enabled: bool,
    allow_shell: bool,
    confirmed: bool,
    auto_confirm: list[str],
) -> PermissionDecision:
    if Capability.CAMERA in capabilities and not camera_enabled:
        return PermissionDecision(False, False, "La cámara está desactivada en config.yaml")
    if Capability.EXECUTE in capabilities and not allow_shell:
        return PermissionDecision(False, False, "EXECUTE está desactivado")
    if Capability.DESTRUCTIVE in capabilities and not confirmed:
        return PermissionDecision(
            False,
            True,
            "Operación destructiva. Requiere autorización local.",
        )
    return PermissionDecision(True, False, "ok")
