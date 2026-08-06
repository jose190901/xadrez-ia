"""Análise pós-jogo: avaliação por lance, erros e melhores lances.

`GameAnalyzer` percorre a partida aplicando a busca em cada posição.
Para cada lance do humano classifica: best, good, inaccuracy, mistake
ou blunder, e sugere o melhor lance alternativo.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

import chess

from engine.evaluation import Evaluator
from engine.minimax import MoveSearcher
from data.models import GameAnalysis, MoveAnnotation


class GameAnalyzer:
    """Analisa uma partida lance a lance com busca alfa-beta."""

    def __init__(self, depth: int = 4, time_per_position: float = 0.6) -> None:
        self.depth = depth
        self.time_per_position = time_per_position
        self.evaluator = Evaluator()
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    # ------------------------------------------------------------------
    def analyze(self, pgn: str, human_color: str,
                level: int = 3) -> GameAnalysis:
        """Analisa partida PGN e preenche GameAnalysis."""
        analysis = GameAnalysis(game_id=0)
        moves = self._parse_pgn(pgn)
        if not moves:
            return analysis

        board = chess.Board()
        side = 0 if human_color == "white" else 1
        annotations: List[MoveAnnotation] = []
        curve = [self._eval_position(board)]

        for i, mv in enumerate(moves):
            if self._cancel:
                break
            eval_before = curve[-1]
            san = board.san(mv)
            board.push(mv)
            eval_after = self._eval_position(board)
            curve.append(eval_after)

            if i % 2 == side:
                delta = eval_after - eval_before
                if human_color == "black":
                    delta = -delta
                classification, threshold = self._classify(delta)
                suggested = None
                if classification in ("inaccuracy", "mistake", "blunder"):
                    suggested = self._find_best(board)
                annotations.append(MoveAnnotation(
                    move_number=i // 2 + 1,
                    san=san,
                    player_color=human_color,
                    eval_before=round(eval_before, 1),
                    eval_after=round(eval_after, 1),
                    eval_delta=round(delta, 1),
                    classification=classification,
                    suggested=suggested,
                ))

        analysis.advantage_curve = [round(v, 1) for v in curve]
        analysis.errors = [a.__dict__ for a in annotations
                          if a.classification in ("mistake", "blunder")]
        analysis.blunders = [a.__dict__ for a in annotations
                             if a.classification == "blunder"]
        analysis.best_moves = [a.__dict__ for a in annotations
                               if a.classification == "best"]
        analysis.accuracy = self._accuracy(annotations)
        return analysis

    # ------------------------------------------------------------------
    def _parse_pgn(self, pgn: str) -> List[chess.Move]:
        board = chess.Board()
        out = []
        for t in pgn.split():
            if "." in t or t in ("1-0", "0-1", "1/2-1/2"):
                continue
            try:
                mv = board.parse_san(t)
                out.append(mv)
                board.push(mv)
            except Exception:
                continue
        return out

    def _eval_position(self, board: chess.Board) -> float:
        if board.is_game_over():
            if board.is_checkmate():
                return -100000 if board.turn == chess.WHITE else 100000
            return 0.0
        s = MoveSearcher(evaluator=self.evaluator, max_depth=self.depth,
                         time_limit=self.time_per_position)
        _, score = s.search(board)
        return score

    def _find_best(self, board: chess.Board) -> Optional[str]:
        if board.is_game_over():
            return None
        s = MoveSearcher(evaluator=self.evaluator, max_depth=self.depth,
                         time_limit=self.time_per_position)
        mv, _ = s.search(board)
        if mv is None:
            return None
        try:
            return board.san(mv)
        except Exception:
            return None

    @staticmethod
    def _classify(delta: float) -> Tuple[str, float]:
        if delta <= -250:
            return "blunder", -250
        if delta <= -150:
            return "mistake", -150
        if delta <= -50:
            return "inaccuracy", -50
        return "good", 0

    @staticmethod
    def _accuracy(annotations: List[MoveAnnotation]) -> float:
        if not annotations:
            return 0.0
        penalty = {
            "best": 0,
            "good": 5,
            "inaccuracy": 15,
            "mistake": 30,
            "blunder": 60,
        }
        total = sum(penalty.get(a.classification, 10)
                    for a in annotations)
        return max(0.0, min(100.0, 100 - total))