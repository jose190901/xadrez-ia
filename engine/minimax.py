"""Busca minimax com poda alfa-beta, quiescence e limite de tempo/nos.

Ponto de entrada unico: `MoveSearcher.search`. Respeita `time_limit` e
`node_limit`, e pode ser cancelado via `cancel()`. Feito para rodar em
thread separada da UI.
"""
from __future__ import annotations

import math
import random
import time
from typing import Dict, List, Optional, Tuple

import chess

from engine.evaluation import Evaluator

MATE_SCORE = 100000

_MATERIAL = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}


class _SearchAbort(Exception):
    pass


class MoveSearcher:
    """Busca com poda alfa-beta e aprofundamento iterativo."""

    def __init__(self, evaluator: Optional[Evaluator] = None,
                 max_depth: int = 10, time_limit: float = 2.0,
                 node_limit: int = 200000, randomness: float = 0.0) -> None:
        self.evaluator = evaluator or Evaluator()
        self.max_depth = max_depth
        self.time_limit = time_limit
        self.node_limit = node_limit
        self.randomness = randomness
        self._deadline = 0.0
        self._nodes = 0
        self._cancel = False

    # ------------------------------------------------------------------
    def cancel(self) -> None:
        self._cancel = True

    def search(self, board: chess.Board) -> Tuple[Optional[chess.Move], float]:
        """Retorna (melhor_lance, score) na visao de quem joga."""
        if board.is_game_over():
            return None, self._result_score(board)
        self._cancel = False
        self._deadline = time.monotonic() + self.time_limit
        self._nodes = 0
        history: Dict[chess.Move, int] = {}

        best_move: Optional[chess.Move] = None
        best_score = 0.0
        try:
            for depth in range(1, self.max_depth + 1):
                ordered = self._order_moves(board, history)
                if not ordered:
                    break
                alpha = -math.inf
                beta = math.inf
                depth_best = None
                depth_score = -math.inf
                for mv in ordered:
                    self._check()
                    board.push(mv)
                    try:
                        val = -self._negamax(board, depth - 1, -beta, -alpha)
                    finally:
                        board.pop()
                    if val > depth_score:
                        depth_score = val
                        depth_best = mv
                    if val > alpha:
                        alpha = val
                    if alpha >= beta:
                        break
                if depth_best is not None:
                    best_move = depth_best
                    best_score = depth_score
                    history[depth_best] = history.get(depth_best, 0) + 1
        except _SearchAbort:
            pass
        if best_move is None:
            legal = list(board.legal_moves)
            if legal:
                best_move = legal[0]
        return best_move, self._from_side(best_score, board.turn)

    # ------------------------------------------------------------------
    def _negamax(self, board: chess.Board, depth: int, alpha: float,
                 beta: float) -> float:
        self._nodes += 1
        self._check()
        if board.is_game_over():
            return self._result_score(board)
        if depth <= 0:
            return self._quiescence(board, alpha, beta)
        moves = list(board.legal_moves)
        if not moves:
            return self._result_score(board)
        best = -math.inf
        for mv in moves:
            board.push(mv)
            try:
                val = -self._negamax(board, depth - 1, -beta, -alpha)
            finally:
                board.pop()
            if val > best:
                best = val
            if val > alpha:
                alpha = val
            if alpha >= beta:
                break
        return best

    def _quiescence(self, board: chess.Board, alpha: float,
                    beta: float) -> float:
        self._nodes += 1
        self._check()
        static = self.evaluator.evaluate(board)
        if static >= beta:
            return beta
        if static > alpha:
            alpha = static
        for mv in self._capture_moves(board):
            board.push(mv)
            try:
                val = -self._quiescence(board, -beta, -alpha)
            finally:
                board.pop()
            if val >= beta:
                return beta
            if val > alpha:
                alpha = val
        return alpha

    # ------------------------------------------------------------------
    def _order_moves(self, board: chess.Board, history: Dict[chess.Move, int]) -> List[chess.Move]:
        moves = list(board.legal_moves)
        scored = []
        for mv in moves:
            s = self._move_score(board, mv, history)
            scored.append((s, mv))
        scored.sort(key=lambda t: t[0], reverse=True)
        return [mv for _, mv in scored]

    def _move_score(self, board: chess.Board, mv: chess.Move,
                    history: Dict[chess.Move, int]) -> float:
        s = 0.0
        s += history.get(mv, 0) * 50
        victim = board.piece_at(mv.to_square)
        if victim:
            s += 10 * _MATERIAL[victim.piece_type] - \
                 _MATERIAL[board.piece_at(mv.from_square).piece_type]
        if mv.promotion:
            s += 800
        if board.is_castling(mv):
            s += 60
        s += random.uniform(0, self.randomness)
        return s

    def _capture_moves(self, board: chess.Board) -> List[chess.Move]:
        return [m for m in board.legal_moves if board.is_capture(m)]

    def _check(self) -> None:
        if self._cancel:
            raise _SearchAbort()
        if self._nodes > self.node_limit:
            raise _SearchAbort()
        if time.monotonic() > self._deadline:
            raise _SearchAbort()

    def _result_score(self, board: chess.Board) -> float:
        if board.is_checkmate():
            return -MATE_SCORE if board.turn == chess.WHITE else MATE_SCORE
        return 0.0

    def _from_side(self, val: float, side: chess.Color) -> float:
        return val if side == chess.WHITE else -val