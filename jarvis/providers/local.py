"""Local wake detection and optional offline dictation using Vosk."""

from __future__ import annotations

import json
import re
import wave
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_model(path):
    import vosk

    folder = Path(path).expanduser()
    if not (folder / "am/final.mdl").is_file():
        raise RuntimeError("Falta el modelo de voz. Ejecuta jarvis setup-voice.")
    vosk.SetLogLevel(-1)
    return vosk.Model(str(folder))


def transcript(path, settings):
    from vosk import KaldiRecognizer

    words = []
    with wave.open(str(path), "rb") as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2:
            raise ValueError("Se requiere PCM mono de 16 bits.")
        recognizer = KaldiRecognizer(load_model(settings.vosk_model), stream.getframerate())
        while chunk := stream.readframes(4000):
            if recognizer.AcceptWaveform(chunk):
                words.append(json.loads(recognizer.Result())["text"])
        words.append(json.loads(recognizer.FinalResult())["text"])
    return " ".join(words).strip()


def setup(settings):
    import hashlib
    import tempfile
    import zipfile

    import httpx

    folder = Path(settings.vosk_model).expanduser()
    if (folder / "am/final.mdl").is_file():
        return f"Modelo disponible en {folder}"
    if folder.exists() or folder.is_symlink():
        raise ValueError(f"La ruta {folder} ya existe. Revisa audio.vosk_model.")
    folder.parent.mkdir(parents=True, exist_ok=True)
    name = "vosk-model-small-es-0.42"
    digest = "09b239888f633ef2f0b4e09736e3d9936acfd810bc65d53fad45261762c6511f"
    with tempfile.TemporaryDirectory(dir=folder.parent) as work:
        dest = Path(work) / "model.zip"
        checksum = hashlib.sha256()
        with httpx.stream(
            "GET", f"https://alphacephei.com/vosk/models/{name}.zip", timeout=120, follow_redirects=True
        ) as response:
            response.raise_for_status()
            with dest.open("wb") as out:
                for chunk in response.iter_bytes():
                    out.write(chunk)
                    checksum.update(chunk)
                    if out.tell() > 45_000_000:
                        raise ValueError("Archivo de voz inesperado.")
        if checksum.hexdigest() != digest:
            raise ValueError("No se pudo comprobar el modelo de voz.")
        with zipfile.ZipFile(dest) as z:
            z.extractall(work)
        (Path(work) / name).rename(folder)
    return f"Modelo listo en {folder}. Ejecuta jarvis listen."


SHORT_COMMANDS = [
    "jarvis abre firefox",
    "jarvis abre el navegador",
    "jarvis abre youtube",
    "jarvis abre google",
    "jarvis abre chrome",
    "jarvis busca en google",
    "jarvis abre el editor de código",
    "jarvis sube el volumen",
    "jarvis baja el volumen",
]


def _word_results(raw):
    # Vosk can format decimal fields using Qt's LC_NUMERIC. Repair only
    # word metadata, never the transcript or the process-wide locale.
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        fixed = re.sub(r'("(?:conf|start|end)"\s*:\s*\d+),(\d+)(?=\s*[,}])', r"\1.\2", raw)
        data = json.loads(fixed)
    return data.get("result", [])


def _grammar(path, settings, phrases):
    from vosk import KaldiRecognizer

    with wave.open(str(path), "rb") as stream:
        detector = KaldiRecognizer(
            load_model(settings.vosk_model), stream.getframerate(), json.dumps(phrases, ensure_ascii=False)
        )
        detector.SetWords(True)
        parts = []
        while chunk := stream.readframes(8000):
            if detector.AcceptWaveform(chunk):
                parts.extend(_word_results(detector.Result()))
        parts.extend(_word_results(detector.FinalResult()))
    return parts


def activation(path, settings):
    """Require a local wake match before decoding an instruction."""
    from ..agent import contains_wake

    phrases = ["hola jarvis", "jarvis hola", "jarvis estás ahí", "jarvis háblame", "jarvis", "[unk]"]
    phrases.extend(
        w
        for w in settings.wake_words
        if w not in {"jarvis", "yarbis", "jarbis", "harvis", "yarvis", "jarvi", "jar bis"}
    )
    parts = _grammar(path, settings, phrases)
    matches = [p for p in parts if p.get("conf", 0) >= 0.88 and contains_wake(p["word"], settings)]
    if not matches:
        return ""
    if settings.wake_transcriber == "providers":
        from .stt import transcribe

        full = transcribe(path, settings)
    else:
        full = transcript(path, settings)
    # A narrow second pass can disambiguate foreign app names. Require
    # matching verb, short utterance, high confidence and local approval.
    words = full.lower().split()
    if len(words) in range(3, 7) and words[1] in {"abre", "sube", "baja", "busca"}:
        known = _grammar(path, settings, [*SHORT_COMMANDS, "jarvis", "[unk]"])
        phrase = " ".join(part["word"] for part in known)
        if (
            phrase in SHORT_COMMANDS
            and len(known) >= len(words)
            and known[1]["word"] == words[1]
            and all(p["conf"] >= 0.93 for p in known)
            and "y" not in words[2:-1]
        ):
            return phrase
    # Recognizers can disagree about how a name is spelled. Accept only the
    # part after a high-confidence initial name for a short list of verbs.
    if (
        any(p["word"] in {"hola", "háblame", "estás"} and p["conf"] >= 0.92 for p in parts)
        and len(full.split()) <= 3
    ):
        return "jarvis"
    if contains_wake(full, settings):
        return full
    words = full.split()
    if (
        matches[0]["start"] < 0.45
        and len(words) > 1
        and words[1]
        in {
            "abre",
            "busca",
            "muestra",
            "sube",
            "baja",
            "reproduce",
            "pausa",
            "dime",
            "qué",
            "lee",
            "crea",
            "edita",
        }
    ):
        return "jarvis " + " ".join(words[1:])
    if len(words) <= 3:
        return "jarvis"
    return ""
