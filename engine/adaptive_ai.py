"""IA adaptativa: aprende padroes do jogador e ajusta pesos da avaliacao.

Usa `Database` para persistir pesos adaptativos e padroes detectados.
Apos cada partida, `record_game` recalcula preferencias de abertura e
ajusta os pesos heurísticos com base no desempenho do jogador.
"""
from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import chess

from data.database import Database
from data.models import GameRecord
from engine.evaluation import Evaluator
from engine.minimax import MoveSearcher

LEVEL_CONFIG = {
    1: {"depth": 2, "time": 0.4, "randomness": 45},
    2: {"depth": 2, "time": 0.8, "randomness": 25},
    3: {"depth": 3, "time": 1.2, "randomness": 10},
    4: {"depth": 4, "time": 2.0, "randomness": 4},
    5: {"depth": 5, "time": 3.0, "randomness": 1},
}


class AdaptiveChessAI:
    """Motor com aprendizado continuo sobre o jogador humano."""

    def __init__(self, db: Optional[Database] = None,
                 db_path: Optional[Path] = None) -> None:
        self.db = db or Database(db_path)
        self.evaluator = Evaluator()
        defaults = self.evaluator.DEFAULT_WEIGHTS
        self.db.set_default_weights(defaults)
        self._load_weights()

    # ------------------------------------------------------------------
    def _load_weights(self) -> None:
        self.weights: Dict[str, float] = self.db.get_weights(
            self.evaluator.DEFAULT_WEIGHTS)
        self.evaluator.weights = dict(self.weights)

    def save_weights(self) -> None:
        for feature, w in self.weights.items():
            self.db.upsert_weight(feature, w)

    # ------------------------------------------------------------------
    def choose_move(self, board: chess.Board, level: int = 3) -> Optional[chess.Move]:
        """Escolhe lance para a IA no nivel dado."""
        cfg = LEVEL_CONFIG.get(level, LEVEL_CONFIG[3])
        searcher = MoveSearcher(
            evaluator=self.evaluator,
            max_depth=cfg["depth"],
            time_limit=cfg["time"],
            randomness=cfg["randomness"],
        )
        mv, _ = searcher.search(board)
        return mv

    # ------------------------------------------------------------------
    # Aprendizado pos-partida
    # ------------------------------------------------------------------
    def record_game(self, game: GameRecord, human_moves: List[Tuple[str, float]]) -> int:
        """Registra partida e dispara todas as atualizacoes de aprendizado."""
        self.analyze_player_patterns(human_moves, game)
        self.adjust_opening_preferences(game)
        self.adjust_evaluation_weights(game, human_moves)
        return self.db.insert_game(game)

    def analyze_player_patterns(self, human_moves: List[Tuple[str, float]],
                                game: GameRecord) -> None:
        """Extrai padroes recorrentes dos lances do humano e registra no DB."""
        if not human_moves:
            return
        win = game.result in ("1-0", "0-1") and \
            (game.result == "1-0") == (game.human_color == "white")
        patterns = []

        times = [t for _, t in human_moves if t > 0]
        avg_time = sum(times) / len(times) if times else 0.0
        if avg_time < 3.0:
            patterns.append(("rapido_demais", True))
        elif avg_time > 30.0:
            patterns.append(("pensa_demais", True))

        quick_takes = sum(1 for _, t in human_moves if t < 1.5)
        if quick_takes > len(human_moves) * 0.4:
            patterns.append(("lances_rapidos_demais", False))

        pieces_lost = self._count_pieces_off(game.pgn)
        if pieces_lost > 2:
            patterns.append(("entrega_material", False))

        if not patterns:
            patterns.append(("equilibrado", win))

        for pat, good in patterns:
            self.db.bump_pattern(pat, good)

    def adjust_opening_preferences(self, game: GameRecord) -> None:
        """Reforça a abertura usada na partida (bump de preferencia)."""
        if not game.opening:
            return
        key = f"opening:{game.opening}"
        good = game.result == "1/2-1/2"
        if game.result == "1-0" and game.human_color == "white":
            good = True
        if game.result == "0-1" and game.human_color == "black":
            good = True
        self.db.bump_pattern(key, good, delta=3)

    def adjust_evaluation_weights(self, game: GameRecord,
                                  human_moves: List[Tuple[str, float]]) -> None:
        """Ajusta pesos heuristicos conforme pontos fortes/fragilidades."""
        deltas: Dict[str, float] = {}
        avg_time = 0.0
        if human_moves:
            times = [t for _, t in human_moves if t > 0]
            avg_time = sum(times) / len(times) if times else 0.0

        pieces_lost = self._count_pieces_off(game.pgn)
        if pieces_lost > 2:
            deltas["material"] = -0.03
            deltas["pawn_structure"] = 0.04

        if avg_time < 3.0:
            deltas["king_safety"] = 0.04
            deltas["center"] = 0.02

        if game.result == "1/2-1/2":
            deltas["mobility"] = 0.02

        for feature, d in deltas.items():
            old = self.weights.get(feature, 1.0)
            new = max(0.0, min(2.0, old + d))
            self.weights[feature] = new
        self.evaluator.weights = dict(self.weights)
        self.save_weights()

    # ------------------------------------------------------------------
    def _count_pieces_off(self, pgn: str) -> int:
        """Conta peças capturadas (excluindo peões) ao longo da partida."""
        total = 0
        try:
            board = chess.Board()
            for t in pgn.split():
                if "." in t:
                    t = t.split(".", 1)[1]
                if t in ("1-0", "0-1", "1/2-1/2"):
                    break
                if not t:
                    continue
                try:
                    mv = board.parse_san(t)
                except Exception:
                    continue
                captured = board.piece_at(mv.to_square)
                if captured and captured.piece_type != chess.KING \
                        and captured.piece_type != chess.PAWN:
                    total += 1
                board.push(mv)
        except Exception:
            return total
        return total

    def opening_preference(self) -> str:
        rows = self.db.all_patterns()
        for r in rows:
            if str(r["pattern"]).startswith("opening:"):
                return str(r["pattern"]).split(":", 1)[1]
        return ""

    def favorite_patterns(self, top: int = 5) -> List[dict]:
        rows = self.db.all_patterns()
        out = []
        for r in rows:
            pat = str(r["pattern"])
            if pat.startswith("opening:"):
                continue
            out.append({"pattern": pat, "occurrences": r["occurrences"],
                        "success_rate": r["success_rate"]})
        return out[:top]