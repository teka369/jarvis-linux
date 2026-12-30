from __future__ import annotations

import json
from typing import Any

import httpx

from ..config import Settings


def _tool_schemas() -> list[dict[str, Any]]:
    from ..tools import get_registry

    return get_registry().openai_tools()


class ProviderError(RuntimeError):
    pass


BASES = {
    "groq": "https://api.groq.com/openai/v1",
    "nvidia": "https://integrate.api.nvidia.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "xai": "https://api.grok.com/v1",
    "ollama": "http://127.0.0.1:11434/v1",
}


def complete(messages: list[dict[str, str]], settings: Settings) -> dict[str, Any]:
    from .cli import plan

    errors = []
    for name in settings.llm_order:
        try:
            if name in {"codex", "grok-cli"}:
                result = plan(name, messages, _tool_schemas())
            elif name == "gemini":
                result = _gemini(messages, settings)
            elif name == "anthropic":
                result = _anthropic(messages, settings)
            elif name in BASES:
                key = "ollama" if name == "ollama" else getattr(settings, f"{name}_api_key")
                result = _openai_compatible(
                    messages,
                    settings,
                    base=BASES[name],
                    key=key,
                    model=getattr(settings, f"{name}_llm_model"),
                )
            else:
                raise ProviderError("proveedor desconocido")
            calls = result.get("tools", [])
            if not isinstance(calls, list) or not isinstance(result.get("text", ""), str):
                raise ValueError()
            for call in calls:
                if not isinstance(call.get("name"), str) or not isinstance(call.get("arguments"), dict):
                    raise ValueError()
            if not calls and not result.get("text", "").strip():
                raise ProviderError("respuesta vacía")
            return {**result, "provider": name}
        except ProviderError as exc:
            errors.append(f"{name}: {exc}")
        except httpx.HTTPStatusError as exc:
            errors.append(f"{name}: HTTP {exc.response.status_code}")
        except Exception as exc:
            errors.append(f"{name}: {type(exc).__name__}")
    raise ProviderError("No hay modelo disponible. " + " | ".join(errors))


def _anthropic(messages, settings):
    if not settings.anthropic_api_key:
        raise ProviderError("Falta ANTHROPIC_API_KEY")
    functions = [t["function"] for t in _tool_schemas()]
    payload = {
        "model": settings.anthropic_llm_model,
        "max_tokens": 4096,
        "system": messages[0]["content"],
        "messages": [m for m in messages if m["role"] != "system"],
        "tools": [
            {"name": f["name"], "description": f["description"], "input_schema": f["parameters"]}
            for f in functions
        ],
    }
    response = httpx.post(
        "https://api.anthropic.com/v1/messages",
        json=payload,
        timeout=90,
        headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01"},
    )
    response.raise_for_status()
    blocks = response.json()["content"]
    return {
        "text": " ".join(b["text"] for b in blocks if b["type"] == "text"),
        "tools": [{"name": b["name"], "arguments": b["input"]} for b in blocks if b["type"] == "tool_use"],
    }


def _openai_compatible(messages, settings, *, base, key, model):
    if not key:
        raise ProviderError("Falta API key")
    payload = {
        "model": model,
        "messages": messages,
        "tools": _tool_schemas(),
        "tool_choice": "auto",
    }
    response = httpx.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=payload,
        timeout=90,
    )
    response.raise_for_status()
    choice = response.json()["choices"][0]["message"]
    parsed = []
    for call in choice.get("tool_calls") or []:
        fn = call.get("function") or {}
        args = fn.get("arguments") or "{}"
        try:
            parsed_args = json.loads(args)
        except json.JSONDecodeError as exc:
            raise ProviderError("argumentos de herramienta inválidos") from exc
        parsed.append({"name": fn.get("name"), "arguments": parsed_args})
    return {"text": (choice.get("content") or "").strip(), "tools": parsed}


def _gemini(messages, settings):
    if not settings.gemini_api_key:
        raise ProviderError("Falta GEMINI_API_KEY")
    system = next((m["content"] for m in messages if m["role"] == "system"), "")
    contents = []
    for message in messages:
        if message["role"] == "system":
            continue
        role = "user" if message["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": message["content"]}]})
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.3},
        "tools": [_gemini_tools()],
    }
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_llm_model}:generateContent"
    )
    response = httpx.post(url, json=payload, headers={"x-goog-api-key": settings.gemini_api_key}, timeout=90)
    response.raise_for_status()
    body = response.json()
    parts = (((body.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
    text_bits = []
    tools = []
    for part in parts:
        if "text" in part:
            text_bits.append(part["text"])
        fc = part.get("functionCall") or part.get("function_call")
        if fc:
            tools.append({"name": fc.get("name"), "arguments": fc.get("args") or {}})
    return {"text": "\n".join(text_bits).strip(), "tools": tools}


def _gemini_tools():
    decls = []
    for tool in _tool_schemas():
        fn = tool["function"]
        decls.append({"name": fn["name"], "description": fn["description"], "parameters": fn["parameters"]})
    return {"function_declarations": decls}
