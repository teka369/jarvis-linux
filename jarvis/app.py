from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from .agent import reply
from .config import load_settings
from .desktop.appearance import detect
from .desktop.integration import GENERATED, sync
from .providers.cli import connect
from .ui import ipc

MODES = [
    "listen",
    "once",
    "text",
    "doctor",
    "ui",
    "trigger",
    "hide",
    "show",
    "stop-ui",
    "cancel",
    "preview",
    "adapt",
    "connect",
    "setup-voice",
    "ptt-start",
    "ptt-stop",
]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="jarvis")
    parser.add_argument("mode", nargs="?", default="ui", choices=MODES)
    parser.add_argument("prompt", nargs="*")
    parser.add_argument("--silent", action="store_true", help="Responder solo por texto")
    args = parser.parse_intermixed_args(argv)
    try:
        settings = load_settings()
    except Exception as exc:
        print(f"Revisa config.yaml y .env ({type(exc).__name__}).", file=sys.stderr)
        return 2
    if args.silent:
        settings.tts_engine = "off"
    arg = " ".join(args.prompt).strip()
    try:
        if args.mode == "doctor":
            return doctor(settings)
        if args.mode == "connect":
            return connect(arg)
        if args.mode == "setup-voice":
            from .providers.local import setup

            print(setup(settings))
            return 0
        if args.mode == "adapt":
            if arg not in ("", "preview", "apply", "remove"):
                parser.error("Usa jarvis adapt [preview|apply|remove]")
            profile = detect(settings)
            print(
                json.dumps(
                    {
                        "perfil": asdict(profile),
                        "directorio": str(GENERATED),
                        "cambios": sync(profile, arg or "preview"),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        if args.mode in {"ui", "preview", "listen"}:
            initial = "trigger" if args.mode == "ui" and arg == "trigger" else args.mode
            if initial != "preview" and ipc.send(
                {"listen": "wake", "trigger": "trigger"}.get(initial, "show")
            ):
                return 0
            from .ui.session import run_ui

            return run_ui(initial, settings)
        if args.mode == "trigger":
            if not ipc.send("trigger"):
                # Start without blocking the compositor shortcut, preserving the first activation.
                subprocess.Popen(
                    [
                        sys.executable,
                        *(["-I"] if sys.flags.isolated else []),
                        "-m",
                        "jarvis",
                        "ui",
                        "trigger",
                    ],
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                )
            return 0
        if args.mode in {"hide", "show", "stop-ui", "cancel", "ptt-start", "ptt-stop"}:
            return 0 if ipc.send("quit" if args.mode == "stop-ui" else args.mode) else 1
        if args.mode == "once":
            if ipc.send("once"):
                return 0
            from .audio import record_utterance
            from .providers.stt import transcribe

            with tempfile.TemporaryDirectory() as tmp:
                path = record_utterance(settings, Path(tmp) / "voice.wav", primed=True)
                if not path.stat().st_size:
                    print("No detecté voz.")
                    return 1
                arg = transcribe(path, settings)
        if not arg:
            parser.error("Falta una instrucción.")
        spoken = reply(arg, settings, [], voice=args.mode == "once")
        print(spoken)
        if settings.tts_engine != "off":
            from .audio import speak

            try:
                speak(spoken, settings)
            except Exception as exc:
                print(f"Audio no disponible ({type(exc).__name__}).", file=sys.stderr)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Jarvis: {exc}", file=sys.stderr)
        return 1


def doctor(settings):
    from .desktop.session import desktop, monitors
    from .vision.camera import probe

    print("Sesión:", desktop(), "· UI:", "activa" if ipc.is_running() else "apagada")
    print("LLM:", ", ".join(settings.llm_order))
    print("STT:", ", ".join(settings.stt_order), "· voz:", settings.tts_engine)
    print("Visión:", ", ".join(settings.vision_order))
    print(
        "Claves presentes:",
        ", ".join(k[:-8] for k, v in vars(settings).items() if k.endswith("_api_key") and v) or "ninguna",
    )
    print(
        "Vosk:",
        "instalado"
        if (Path(settings.vosk_model).expanduser() / "am/final.mdl").is_file()
        else "usa jarvis setup-voice",
    )
    if settings.openrouter_llm_model == "openrouter/auto":
        print(
            "Aviso: tu configuración conserva openrouter/auto. Para el enrutador gratuito usa openrouter/free."
        )
    try:
        for m in monitors():
            print("Pantalla:", m)
    except Exception as exc:
        print("Geometría sin verificar:", exc)
    print("Archivos de estilo:", ", ".join(detect(settings).sources) or "perfil predeterminado")
    for name in (
        "hyprctl",
        "grim",
        "kdotool",
        "kscreen-doctor",
        "spectacle",
        "ydotool",
        "wtype",
        "code",
        "codex",
        "grok",
        "claude",
        "espeak-ng",
        "ffmpeg",
        "ollama",
    ):
        print(f"{name}: {shutil.which(name) or 'ausente'}")
    for name in ("PySide6.QtWidgets", "moderngl", "sounddevice", "vosk", "gi.repository.Atspi"):
        try:
            if name == "gi.repository.Atspi":
                import gi

                gi.require_version("Atspi", "2.0")
            __import__(name)
            print(f"{name}: disponible")
        except (ImportError, OSError, ValueError):
            print(f"{name}: ausente")
    print("Cámaras:", len(probe()["devices"]))
    return 0
