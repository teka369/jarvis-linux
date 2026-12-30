from __future__ import annotations

import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

from ..config import Settings
from ..core.events import BUS


def record_utterance(settings: Settings, dest: Path, primed=False, stop=None, held=False) -> Path:
    """Monophonic PCM, short pre-roll to preserve initial consonants, no fake silence."""
    import sounddevice as sd

    rate = settings.sample_rate
    block = round(rate * 0.02)
    pre = deque(maxlen=14)
    chunks = []
    silent = voiced = 0
    start = time.monotonic()
    gate = max(0.001, settings.energy_threshold)
    with sd.InputStream(samplerate=rate, channels=1, dtype="float32", blocksize=block) as stream:
        while not (stop and stop.is_set()):
            if len(chunks) * block >= rate * settings.max_utterance_seconds:
                break
            if not chunks and time.monotonic() - start >= (5 if primed else 8):
                break
            data, _ = stream.read(block)
            frame = np.ravel(data).copy()
            energy = float(np.sqrt(np.mean(frame * frame)))
            if primed:
                BUS.set_energy(energy * 8)
            if not chunks and energy < gate:
                pre.append(frame)
                continue
            if not chunks:
                chunks.extend(pre)
            chunks.append(frame)
            if energy >= gate:
                silent = 0
                voiced += 1
            else:
                silent += 1
                if not held and silent * 0.02 >= settings.silence_seconds:
                    break
    BUS.set_energy(0)
    if voiced < 4:
        dest.write_bytes(b"")
        return dest
    pcm = np.clip(np.concatenate(chunks) * 32767, -32768, 32767).astype("<i2")
    with wave.open(str(dest), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(pcm.tobytes())
    return dest
