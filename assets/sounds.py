"""Gerenciador de sons: gera efeitos WAV offline e toca com QtMultimedia.

Os WAV são sintetizados em tempo de execução (sem depender de assets
externos) e cacheados em %LOCALAPPDATA%/XadrezIA/sounds. Funciona tanto
em fonte quanto no executável gerado por PyInstaller.
"""
from __future__ import annotations

import math
import os
import wave
from pathlib import Path
from typing import Dict, Optional

SAMPLE_RATE = 22050


def _write_wav(path: Path, samples: list) -> None:
    import struct
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        data = b"".join(struct.pack(
            "<h", max(-32768, min(32767, int(s * 0.9 * 32767))))
            for s in samples)
        w.writeframes(data)


def _envelope(i: int, n: int, attack: float = 0.02,
              release: float = 0.4) -> float:
    p = i / max(1, n)
    a = min(1.0, p / attack) if attack else 1.0
    r = max(0.0, 1.0 - max(0.0, p - (1.0 - release)) / release) if release \
        else 1.0
    return a * r


def _sine(freq: float, n: int) -> list:
    return [math.sin(2 * math.pi * freq * i / SAMPLE_RATE) * _envelope(i, n)
            for i in range(n)]


def _mix(*tracks: list) -> list:
    length = max(len(t) for t in tracks)
    out = []
    for i in range(length):
        s = 0.0
        for t in tracks:
            if i < len(t):
                s += t[i]
        out.append(s)
    return out


def _tone_click(dur: float, freq: float, decay: float = 12.0) -> list:
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-decay * t)
        out.append(math.sin(2 * math.pi * freq * t) * env)
    return out


def build_sounds() -> Dict[str, Path]:
    """Gera (se preciso) todos os WAV e devolve mapa nome->caminho."""
    base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    folder = base / "XadrezIA" / "sounds"
    folder.mkdir(parents=True, exist_ok=True)

    bank = {}

    move = _tone_click(0.05, 750, 25) + [0.0] * int(SAMPLE_RATE * 0.01) + \
        _tone_click(0.05, 1200, 30)
    bank["move"] = move

    capture = _tone_click(0.03, 1500, 40) + [0.0] * 300 + \
        _tone_click(0.09, 500, 9)
    bank["capture"] = capture

    check = _mix(_tone_click(0.07, 900, 12), _tone_click(0.07, 600, 12)) + \
        [0.0] * 200 + _tone_click(0.08, 900, 12)
    bank["check"] = check

    illegal = _sine(170, int(SAMPLE_RATE * 0.15))
    bank["illegal"] = illegal

    n = int(SAMPLE_RATE * 0.32)
    win = _mix(*[_sine(f, n) for f in (523, 659, 784, 1046)]) + [0.0] * 200 + \
        _mix(*[_sine(f, n) for f in (1046, 784)])
    bank["win"] = win

    lose = _mix(*[_sine(f, n) for f in (440, 349, 294, 220)]) + [0.0] * 200 + \
        _mix(*[_sine(f, n) for f in (220, 196)])
    bank["lose"] = lose

    draw = _mix(*[_sine(f, n) for f in (392, 494, 587)]) + [0.0] * 200 + \
        _mix(*[_sine(f, n) for f in (587, 494, 392)])
    bank["draw"] = draw

    start = _mix(*[_sine(f, n) for f in (330, 392)]) + [0.0] * 200 + \
        _mix(*[_sine(f, n) for f in (494, 659)])
    bank["start"] = start

    paths: Dict[str, Path] = {}
    for name, samples in bank.items():
        p = folder / f"{name}.wav"
        # sempre regrava: garante que amostras atualizadas cheguem ao usuário
        _write_wav(p, samples)
        paths[name] = p
    return paths


class SoundManager:
    """Toca efeitos sonoros usando áudio nativo do Windows.

    Usa winsound (stdlib) com SND_ASYNC: confiável, não-bloqueante e
    sem depender de plugins do QtMultimedia no executável. Em outras
    plataformas usa QSoundEffect.
    """

    def __init__(self) -> None:
        self._paths: Dict[str, Path] = {}
        try:
            self._paths = build_sounds()
            self._use_native = True
        except Exception:
            self._use_native = False
        self._effects = None

    def play(self, name: str) -> None:
        path = self._paths.get(name)
        if path is None:
            return
        if self._use_native:
            try:
                import winsound
                winsound.PlaySound(
                    str(path),
                    winsound.SND_FILENAME | winsound.SND_ASYNC
                    | winsound.SND_NODEFAULT)
            except Exception:
                pass
            return
        # fallback QtMultimedia para outras plataformas
        try:
            if self._effects is None:
                from PySide6.QtCore import QUrl
                from PySide6.QtMultimedia import QSoundEffect
                self._effects = {}
                for n, p in self._paths.items():
                    fx = QSoundEffect()
                    fx.setSource(QUrl.fromLocalFile(str(p)))
                    self._effects[n] = fx
            self._effects[name].play()
        except Exception:
            pass