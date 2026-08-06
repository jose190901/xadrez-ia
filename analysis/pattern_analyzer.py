"""Detecção de padrões estratégicos na partida do jogador.

Complementa `GameAnalyzer`: procura padrões estruturais recorrentes
(Penso demais, captura a vista, perde material, etc.) além da
qualificação por lance.
"""
from __future__ import annotations

from typing import List

import chess


class PatternAnalyzer:
    """Extrai padrões comportamentais de uma partida."""

    def __init__(self) -> None:
        pass

    def analyze(self, pgn: str, moves: List[str],
                times: List[float]) -> List[str]:
        """Retorna lista de padrões detectados (strings legíveis)."""
        found: List[str] = []
        human_moves = [m for m in moves if " " not in m or m.strip().endswith(" ")]
        _ = human_moves

        if times:
            avg = sum(times) / len(times)
            if avg < 3.0:
                found.append("Muito rápido: analisa pouco antes de jogar")
            elif avg > 30.0:
                found.append("Pensa muito em cada lance")
            slow = sum(1 for t in times if t < 1.5)
            if slow > len(times) * 0.4:
                found.append("Muitos lances impulsivos")

        captures = self._count_captures(pgn)
        if captures > 4:
            found.append("Jogo tático: muitas trocas")
        piece_left = self._pieces_left(pgn)
        if piece_left > 4:
            found.append("Atrasa desenvolvimento de peças menores")

        if not found:
            found.append("Estilo equilibrado, sem padrões marcantes")
        return found

    def _count_captures(self, pgn: str) -> int:
        board = chess.Board()
        n = 0
        for t in pgn.split():
            if "." in t or t in ("1-0", "0-1", "1/2-1/2"):
                continue
            try:
                mv = board.parse_san(t)
                if board.is_capture(mv) or "x" in t:
                    n += 1
                board.push(mv)
            except Exception:
                continue
        return n

    def _pieces_left(self, pgn: str) -> int:
        b = chess.Board()
        for t in pgn.split():
            if "." in t or t in ("1-0", "0-1", "1/2-1/2"):
                continue
            try:
                b.push_san(t)
            except Exception:
                continue
        knights = len(b.pieces(chess.KNIGHT, chess.WHITE)) + len(
            b.pieces(chess.KNIGHT, chess.BLACK))
        bishops = len(b.pieces(chess.BISHOP, chess.WHITE)) + len(
            b.pieces(chess.BISHOP, chess.BLACK))
        return knights + bishops