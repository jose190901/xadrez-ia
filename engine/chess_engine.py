"""Motor de gerenciamento de partida: agrega tabuleiro, IA, histórico.

Fornece `GameSession` com estado da partida (quem é o humano, nível,
registro de lances e tempos) e delega escolha de lance para a IA
adaptativa. Também detecta fim de jogo e produz PGN para análise.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import List, Optional, Tuple

import chess

from data.database import Database
from data.models import GameRecord
from engine.adaptive_ai import AdaptiveChessAI


class GameSession:
    """Uma partida humana contra a IA."""

    def __init__(self, human_color: str = "white", level: int = 3,
                 db_path: Optional[Path] = None,
                 ai: Optional[AdaptiveChessAI] = None) -> None:
        self.human_color = human_color
        self.level = level
        self.board = chess.Board()
        self.ai = ai or AdaptiveChessAI(db_path=db_path)
        self.moves: List[str] = []           # SAN
        self.times: List[float] = []         # tempo por lance (humano)
        self.move_kinds: List[str] = []      # move | capture | check
        self._last_move_start = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    @property
    def human_plays(self) -> bool:
        side = chess.WHITE if self.human_color == "white" else chess.BLACK
        return self.board.turn == side

    @property
    def is_over(self) -> bool:
        return self.board.is_game_over()

    def result(self) -> str:
        if not self.board.is_game_over():
            return ""
        if self.board.is_checkmate():
            if self.board.turn == chess.WHITE:
                return "0-1"
            return "1-0"
        return "1/2-1/2"

    # ------------------------------------------------------------------
    def start_human_timer(self) -> None:
        if self.human_plays:
            self._last_move_start = time.monotonic()

    def human_move(self, mv: chess.Move) -> bool:
        """Aplica lance do humano. Retorna False se ilegal."""
        with self._lock:
            if not self.human_plays or mv not in self.board.legal_moves:
                return False
            if self._last_move_start:
                self.times.append(time.monotonic() - self._last_move_start)
                self._last_move_start = 0.0
            san = self.board.san(mv)
            kind = self._move_kind(mv)
            self.board.push(mv)
            self.moves.append(san)
            self.move_kinds.append(kind)
            return True

    def ai_move(self) -> Optional[chess.Move]:
        """Solicita lance da IA (bloqueante; use em thread na UI).

        A busca roda numa cópia do tabuleiro para nunca chacoalhar o
        board da partida (a UI o exibe em tempo real).
        """
        with self._lock:
            if self.human_plays or self.is_over:
                return None
            work = self.board.copy()
            mv = self.ai.choose_move(work, self.level)
            if mv:
                san = self.board.san(mv)
                kind = self._move_kind(mv)
                self.board.push(mv)
                self.moves.append(san)
                self.move_kinds.append(kind)
                return mv
        return None

    def _move_kind(self, mv: chess.Move) -> str:
        """Classifica o lance para efeito sonoro (move/capture/check)."""
        capture = self.board.is_capture(mv)
        probe = self.board.copy()
        probe.push(mv)
        check = probe.is_check()
        if check:
            return "check"
        if capture:
            return "capture"
        return "move"

    # ------------------------------------------------------------------
    def pgn(self) -> str:
        game = self.board
        headers = [
            "[Event \"Chess AI App\"]",
            "[Site \"Local\"]",
            f"[White \"{'Jogador' if self.human_color == 'white' else 'IA'}\"]",
            f"[Black \"{'Jogador' if self.human_color == 'black' else 'IA'}\"]",
            f"[Result \"{self.result() or '*'}\"]",
        ]
        moves = []
        for i, m in enumerate(self.moves):
            if i % 2 == 0:
                moves.append(f"{i // 2 + 1}.")
            moves.append(m)
        san_record = " ".join(moves)
        return "\n".join(headers + [san_record])

    def finish(self) -> Optional[GameRecord]:
        """Finaliza partida e dispara aprendizado. Retorna registro."""
        if not self.is_over:
            return None
        opening = self._detect_opening()
        record = GameRecord(
            result=self.result(),
            opening=opening,
            pgn=self.pgn(),
            white_name="Jogador" if self.human_color == "white" else "IA",
            black_name="IA" if self.human_color == "white" else "Jogador",
            human_color=self.human_color,
            level=self.level,
            moves=list(self.moves),
            time_per_move=list(self.times),
        )
        human_moves = list(zip(self._human_san_moves(), self.times))
        record.id = self.ai.record_game(record, human_moves)
        return record

    def _human_san_moves(self) -> List[str]:
        side = 0 if self.human_color == "white" else 1
        return self.moves[side::2]

    def _detect_opening(self) -> str:
        try:
            from analysis.opening_detector import OpeningDetector
            return OpeningDetector().detect(self.board)
        except Exception:
            return ""