from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
HOME_CFG = Path.home() / ".config" / "jarvis-linux"


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@dataclass
class Settings:
    name: str = "Jarvis"
    language: str = "es"
    wake_words: list[str] = field(default_factory=lambda: ["jarvis"])
    personality: str = "Eres J.A.R.V.I.S."
    sample_rate: int = 16000
    channels: int = 1
    max_utterance_seconds: float = 12.0
    silence_seconds: float = 1.1
    energy_threshold: float = 0.012
    tts_voice: str = "es-CO-GonzaloNeural"
    tts_rate: str = "+8%"
    tts_volume: str = "+0%"
    stt_order: list[str] = field(default_factory=lambda: ["vosk", "groq", "gemini"])
    llm_order: list[str] = field(default_factory=lambda: ["openrouter", "groq", "gemini", "nvidia"])
    vision_order: list[str] = field(default_factory=lambda: ["openrouter", "gemini", "groq"])
    groq_stt_model: str = "whisper-large-v3-turbo"
    groq_llm_model: str = "openai/gpt-oss-120b"
    gemini_llm_model: str = "gemini-2.5-flash"
    gemini_vision_model: str = "gemini-2.5-flash"
    nvidia_llm_model: str = "z-ai/glm-5.3-flash"
    openrouter_llm_model: str = "openrouter/free"
    openai_llm_model: str = "gpt-5-mini"
    anthropic_llm_model: str = "claude-sonnet-4-6"
    xai_llm_model: str = "grok-4.3"
    ollama_llm_model: str = "qwen3:8b"
    openrouter_vision_model: str = "openrouter/free"
    max_steps: int = 10
    wake_enabled: bool = False
    wake_transcriber: str = "local"
    vosk_model: str = "~/.local/share/jarvis-linux/vosk-model-small-es-0.42"
    tts_engine: str = "edge"
    side: str = "auto"
    reduced_motion: bool = False
    hide_after: float = 12.0
    allow_shell: bool = True
    allowed_bins: list[str] = field(default_factory=list)
    forbidden_patterns: list[str] = field(default_factory=list)
    default_browser: str = "firefox"
    terminal: str = "konsole"
    notes_dir: str = "~/Documents/jarvis"
    memory_enabled: bool = True
    camera_enabled: bool = True
    camera_device: str = "auto"
    auto_confirm: list[str] = field(default_factory=list)
    groq_api_key: str = field(default="", repr=False)
    gemini_api_key: str = field(default="", repr=False)
    nvidia_api_key: str = field(default="", repr=False)
    openrouter_api_key: str = field(default="", repr=False)
    xai_api_key: str = field(default="", repr=False)
    openai_api_key: str = field(default="", repr=False)
    anthropic_api_key: str = field(default="", repr=False)

    @property
    def notes_path(self) -> Path:
        return Path(self.notes_dir).expanduser()


def load_settings() -> Settings:
    keys = {
        **dotenv_values(ROOT / ".env", interpolate=False),
        **dotenv_values(HOME_CFG / ".env", interpolate=False),
        **os.environ,
    }
    raw = _load_yaml(ROOT / "config.example.yaml")
    raw = _deep_merge(raw, _load_yaml(ROOT / "config.yaml"))
    raw = _deep_merge(raw, _load_yaml(HOME_CFG / "config.yaml"))
    assistant = raw.get("assistant") or {}
    audio = raw.get("audio") or {}
    tts = raw.get("tts") or {}
    providers = raw.get("providers") or {}
    safety = raw.get("safety") or {}
    desktop = raw.get("desktop") or {}
    camera = raw.get("camera") or {}
    permissions = raw.get("permissions") or {}
    visual = raw.get("visual") or {}
    return Settings(
        name=assistant.get("name", "Jarvis"),
        language=assistant.get("language", "es"),
        wake_words=[w.lower() for w in assistant.get("wake_words", ["jarvis"])],
        personality=(assistant.get("personality") or "Eres J.A.R.V.I.S.").strip(),
        sample_rate=int(audio.get("sample_rate", 16000)),
        channels=int(audio.get("channels", 1)),
        max_utterance_seconds=float(audio.get("max_utterance_seconds", 12)),
        silence_seconds=float(audio.get("silence_seconds", 1.1)),
        energy_threshold=float(audio.get("energy_threshold", 0.012)),
        tts_voice=str(tts.get("voice", "es-CO-GonzaloNeural")),
        tts_rate=str(tts.get("rate", "+8%")),
        tts_volume=str(tts.get("volume", "+0%")),
        stt_order=list(providers.get("stt_order") or ["groq", "gemini"]),
        llm_order=list(providers.get("llm_order") or ["openrouter", "groq", "gemini", "nvidia"]),
        vision_order=list(providers.get("vision_order", ["openrouter", "gemini", "groq"])),
        groq_stt_model=str(providers.get("groq_stt_model", "whisper-large-v3-turbo")),
        groq_llm_model=str(providers.get("groq_llm_model", "openai/gpt-oss-120b")),
        gemini_llm_model=str(providers.get("gemini_llm_model", "gemini-2.5-flash")),
        gemini_vision_model=str(providers.get("gemini_vision_model", "gemini-2.5-flash")),
        nvidia_llm_model=str(providers.get("nvidia_llm_model", "z-ai/glm-5.3-flash")),
        openrouter_llm_model=str(providers.get("openrouter_llm_model", "openrouter/free")),
        openai_llm_model=str(providers.get("openai_llm_model", Settings.openai_llm_model)),
        xai_llm_model=str(providers.get("xai_llm_model", Settings.xai_llm_model)),
        anthropic_llm_model=str(providers.get("anthropic_llm_model", Settings.anthropic_llm_model)),
        ollama_llm_model=str(providers.get("ollama_llm_model", Settings.ollama_llm_model)),
        openrouter_vision_model=str(providers.get("openrouter_vision_model", "openrouter/free")),
        max_steps=max(1, min(24, int(assistant.get("max_steps", 10)))),
        wake_enabled=bool(audio.get("wake_enabled", False)),
        wake_transcriber=str(audio.get("wake_transcriber", "local")),
        vosk_model=str(audio.get("vosk_model", Settings.vosk_model)),
        tts_engine="off" if tts.get("engine") is False else str(tts.get("engine", "edge")),
        side=str(visual.get("side", "auto")),
        reduced_motion=bool(visual.get("reduced_motion", False)),
        hide_after=max(0, float(visual.get("hide_after", 12))),
        allow_shell=bool(safety.get("allow_shell", True)),
        allowed_bins=list(safety.get("allowed_bins") or []),
        forbidden_patterns=list(safety.get("forbidden_patterns") or []),
        default_browser=str(desktop.get("default_browser", "firefox")),
        terminal=str(desktop.get("terminal", "konsole")),
        notes_dir=str(desktop.get("notes_dir", "~/Documents/jarvis")),
        memory_enabled=bool((raw.get("memory") or {}).get("enabled", True)),
        camera_enabled=bool(camera.get("enabled", True)),
        camera_device=str(camera.get("device", "auto")),
        auto_confirm=list(permissions.get("auto_confirm") or []),
        groq_api_key=keys.get("GROQ_API_KEY", ""),
        gemini_api_key=keys.get("GEMINI_API_KEY", ""),
        nvidia_api_key=keys.get("NVIDIA_API_KEY", ""),
        openrouter_api_key=keys.get("OPENROUTER_API_KEY", ""),
        openai_api_key=keys.get("OPENAI_API_KEY", ""),
        anthropic_api_key=keys.get("ANTHROPIC_API_KEY", ""),
        xai_api_key=keys.get("XAI_API_KEY", ""),
    )


def _deep_merge(base, extra):
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out
