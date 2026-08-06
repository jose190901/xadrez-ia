"""Detecção de abertura: mapeia primeiros lances a nomes conhecidos."""
from __future__ import annotations

from typing import List, Optional

import chess

_OPENINGS = [
    (1, ["e4", "c5"], "Abertura Siciliana"),
    (1, ["e4", "e5", "Nf3", "Nc6", "Bb5"], "Abertura Ruy Lopez"),
    (1, ["e4", "e5", "Nf3", "Nc6", "Bc4"], "Abertura Italiana"),
    (1, ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"], "Giuoco Piano"),
    (1, ["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6"], "Defesa dos Dois Cavalos"),
    (1, ["e4", "e5", "Nf3", "Nf6"], "Defesa Petroff"),
    (1, ["e4", "e5", "Nf3", "Nc6", "d4", "exd4", "Nxd4"], "Abertura Escocesa"),
    (1, ["e4", "e5", "d4", "exd4", "c3"], "Gambito do Centro"),
    (1, ["e4", "d5", "exd5", "Qxd5", "Nc3"], "Defesa Escandinava"),
    (1, ["d4", "d5", "c4"], "Gambito da Dama"),
    (1, ["d4", "d5", "c4", "e6"], "Gambito da Dama Recusado"),
    (1, ["d4", "d5", "c4", "dxc4"], "Gambito da Dama Aceito"),
    (1, ["d4", "d5", "c4", "c6"], "Defesa Eslava"),
    (1, ["d4", "Nf6", "c4", "g6"], "Defesa Índia do Rei"),
    (1, ["d4", "Nf6", "c4", "e6"], "Defesa Índia da Dama"),
    (1, ["d4", "Nf6", "c4", "e6", "Nc3", "Bb4"], "Defesa Nimzoíndia"),
    (1, ["d4", "Nf6", "c4", "e6", "Nf3", "b6"], "Índia da Dama (Fianchetto)"),
    (1, ["d4", "d5", "Nf3", "Nf6", "c4", "e6"], "Abertura Semi-Eslava"),
    (1, ["e4", "d6", "d4", "Nf6", "Nc3", "g6"], "Defesa Pirc"),
    (1, ["e4", "c6", "d4", "d5"], "Defesa Caro-Kann"),
    (1, ["e4", "e6", "d4", "d5"], "Defesa Francesa"),
    (1, ["e4", "e5", "f4"], "Gambito do Rei"),
    (1, ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], "Ruy Lopez (Morfy)"),
    (1, ["e4", "e5", "Nf3", "Nc6", "Bb5", "Nf6"], "Defesa Berlim"),
    (1, ["d4", "d5", "c4", "e6", "Nc3", "Nf6", "Bg5", "Be7"],
     "Gambito da Dama (Ortodoxo)"),
    (1, ["d4", "Nf6", "c4", "c5"], "Benoni"),
    (1, ["d4", "Nf6", "c4", "g6", "Nc3", "Bg7", "e4", "d6"],
     "Índia do Rei (Clássica)"),
    (1, ["d4", "Nf6", "c4", "g6", "Nc3", "d5"], "Defesa Grünfeld"),
    (1, ["d4", "f5"], "Defesa Holandesa"),
    (1, ["e4", "b6", "d4", "Bb7"], "Defesa Owen"),
    (1, ["e4", "g6", "d4", "Bg7"], "Defesa Moderna"),
    (1, ["e4", "Nf6"], "Defesa Alekhine"),
    (1, ["e4", "e5", "Nf3", "Nc6", "Nc3"], "Quatro Cavalos"),
    (1, ["e4", "e5", "Nf3", "d6"], "Defesa Philidor"),
    (1, ["e4", "e5", "Nf3", "f5"], "Gambito de Fianchetto do Rei"),
    (1, ["d4", "d5", "e4", "dxe4"], "Gambito do Centro (d4)"),
    (1, ["e4", "e5", "Nc3", "Nf6"], "Abertura Vienense"),
    (1, ["e4", "e5", "Nc3", "Bc5"], "Vienense Clássica"),
    (1, ["c4"], "Abertura Inglesa"),
    (1, ["b3"], "Abertura Nimzowitsch-Larsen"),
    (1, ["g3"], "Abertura do Fianchetto do Rei"),
    (1, ["b4"], "Abertura Polaca"),
    (1, ["f4"], "Abertura Bird"),
    (1, ["a3"], "Abertura Anderssen"),
    (1, ["Nf3"], "Abertura Reti"),
    (1, ["d3"], "Abertura do Peão da Dama"),
    (1, ["c3"], "Abertura Saragossa"),
    (1, ["f4", "d5", "Nf3"], "Abertura Bird (Clássica)"),
]


class OpeningDetector:
    """Detecta nome da abertura pela sequência de SAN."""

    def detect(self, board: chess.Board) -> str:
        return self.match_from_sans(self._collect_sans(board))

    def detect_from_pgn(self, pgn: str) -> str:
        """Detecta abertura a partir de texto PGN (lances sem números)."""
        try:
            b = chess.Board()
            for t in pgn.split():
                if "." in t or t in ("1-0", "0-1", "1/2-1/2"):
                    continue
                b.push_san(t)
            return self.detect(b)
        except Exception:
            return ""

    def _collect_sans(self, board: chess.Board) -> List[str]:
        sans = []
        probe = chess.Board()
        for mv in board.move_stack:
            try:
                sans.append(probe.san(mv))
                probe.push(mv)
            except Exception:
                break
        return sans

    def match_from_sans(self, sans: List[str]) -> str:
        """Retorna nome da abertura mais longa que bate com o prefixo."""
        best = ""
        best_len = 0
        for _, seq, name in _OPENINGS:
            if len(seq) > best_len and self._fits(sans, seq):
                best_len = len(seq)
                best = name
        return best

    @staticmethod
    def _fits(sans: List[str], seq: List[str]) -> bool:
        if len(sans) < len(seq):
            return False
        return [m for m in sans[:len(seq)]] == seq