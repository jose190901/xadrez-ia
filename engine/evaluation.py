"""Avaliação heurística de posições de xadrez.

Retorna o score em centésimos de peão (cp) na perspectiva de quem
está para jogar. Os pesos de cada característica são ajustáveis e
persistidos pela IA adaptativa (AdaptiveChessAI). Em vez de modificar
as tabelas em si, a IA altera os pesos multiplicadores de cada fator.

Toda a avaliação é um valor compreendido aproximadamente entre
-9000 e +9000 cp (com valores extremos apenas em vantagens materiais
gigantes), e o mate é tratado como +100000 pelo buscador.
"""
from __future__ import annotations

from typing import Dict

import chess

# ----------------------------------------------------------------------
# Valores materiais (centésimos de peão)
# ----------------------------------------------------------------------
MATERIAL = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,  # o rei nunca é tomado na prática; tratado na busca
}

# ----------------------------------------------------------------------
# Tabelas de peça-quadrado em ordem a8→h1 (visão das brancas).
# ----------------------------------------------------------------------
PAWN_TABLE = [
     0,  0,  0,  0,  0,  0,  0,  0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
     5,  5, 10, 25, 25, 10,  5,  5,
     0,  0,  0, 20, 20,  0,  0,  0,
     5, -5,-10,  0,  0,-10, -5,  5,
     5, 10, 10,-20,-20, 10, 10,  5,
     0,  0,  0,  0,  0,  0,  0,  0,
]
KNIGHT_TABLE = [
    -50,-40,-30,-30,-30,-30,-40,-50,
    -40,-20,  0,  0,  0,  0,-20,-40,
    -30,  0, 10, 15, 15, 10,  0,-30,
    -30,  5, 15, 20, 20, 15,  5,-30,
    -30,  0, 15, 20, 20, 15,  0,-30,
    -30,  5, 10, 15, 15, 10,  5,-30,
    -40,-20,  0,  5,  5,  0,-20,-40,
    -50,-40,-30,-30,-30,-30,-40,-50,
]
BISHOP_TABLE = [
    -20,-10,-10,-10,-10,-10,-10,-20,
    -10,  0,  0,  0,  0,  0,  0,-10,
    -10,  0,  5, 10, 10,  5,  0,-10,
    -10,  5,  5, 10, 10,  5,  5,-10,
    -10,  0, 10, 10, 10, 10,  0,-10,
    -10, 10, 10, 10, 10, 10, 10,-10,
    -10,  5,  0,  0,  0,  0,  5,-10,
    -20,-10,-10,-10,-10,-10,-10,-20,
]
ROOK_TABLE = [
     0,  0,  0,  0,  0,  0,  0,  0,
     5, 10, 10, 10, 10, 10, 10,  5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
    -5,  0,  0,  0,  0,  0,  0, -5,
     0,  0,  0,  5,  5,  0,  0,  0,
]
QUEEN_TABLE = [
    -20,-10,-10, -5, -5,-10,-10,-20,
    -10,  0,  0,  0,  0,  0,  0,-10,
    -10,  0,  5,  5,  5,  5,  0,-10,
     -5,  0,  5,  5,  5,  5,  0, -5,
      0,  0,  5,  5,  5,  5,  0, -5,
    -10,  5,  5,  5,  5,  5,  0,-10,
    -10,  0,  5,  0,  0,  0,  0,-10,
    -20,-10,-10, -5, -5,-10,-10,-20,
]
KING_TABLE = [
    -30,-40,-40,-50,-50,-40,-40,-30,
    -30,-40,-40,-50,-50,-40,-40,-30,
    -30,-40,-40,-50,-50,-40,-40,-30,
    -30,-40,-40,-50,-50,-40,-40,-30,
    -20,-30,-30,-40,-40,-30,-30,-20,
    -10,-20,-20,-20,-20,-20,-20,-10,
     20, 20,  0,  0,  0,  0, 20, 20,
     20, 30, 10,  0,  0, 10, 30, 20,
]
KING_ENDGAME_TABLE = [
    -50,-40,-30,-20,-20,-30,-40,-50,
    -30,-20,-10,  0,  0,-10,-20,-30,
    -30,-10, 20, 30, 30, 20,-10,-30,
    -30,-10, 30, 40, 40, 30,-10,-30,
    -30,-10, 30, 40, 40, 30,-10,-30,
    -30,-10, 20, 30, 30, 20,-10,-30,
    -30,-30,  0,  0,  0,  0,-30,-30,
    -50,-30,-30,-30,-30,-30,-30,-50,
]

_PST = {
    chess.PAWN: PAWN_TABLE,
    chess.KNIGHT: KNIGHT_TABLE,
    chess.BISHOP: BISHOP_TABLE,
    chess.ROOK: ROOK_TABLE,
    chess.QUEEN: QUEEN_TABLE,
    chess.KING: KING_TABLE,
}

CENTER = {chess.D4, chess.D5, chess.E4, chess.E5}


def mirror_table(table: list) -> list:
    """Espelha uma tabela de peça-quadrado para as pretas."""
    # as tabelas estão na visão das brancas (linha 8 no topo). Para
    # as pretas, refletimos verticalmente.
    out = [0] * 64
    for i in range(64):
        sq = chess.square(i % 8, 7 - (i // 8))
        sq = chess.square_mirror(sq)
        out[i] = table[sq]
    return out


class Evaluator:
    """Avalia uma posição: soma de fatores heurísticos ponderados."""

    DEFAULT_WEIGHTS: Dict[str, float] = {
        "material": 1.0,
        "position": 1.0,          # tabelas peça-quadrado
        "mobility": 0.08,         # mobilidade das peças menores
        "king_safety": 0.10,      # segurança do rei
        "pawn_structure": 0.12,   # estrutura de peões (isolados/duplicados)
        "passers": 0.40,          # peões passados
        "bishop_pair": 0.15,      # par de bispos
        "center": 0.04,           # controle do centro
        "development": 0.06,      # peças desenvolvidas
        "rook_activity": 0.03,    # torres em colunas
        "initiative": 0.03,       # lado com o lance
    }

    def __init__(self, weights: Dict[str, float] | None = None) -> None:
        merged = dict(self.DEFAULT_WEIGHTS)
        if weights:
            for k, v in weights.items():
                merged[k] = float(v)
        self.weights: Dict[str, float] = merged

    # ------------------------------------------------------------------
    def evaluate(self, board: chess.Board) -> float:
        """Score na perspectiva de quem está a jogar."""
        score = self._score(board)
        return score if board.turn == chess.WHITE else -score

    # ------------------------------------------------------------------
    def _score(self, board: chess.Board) -> float:
        w = self.weights
        score = 0.0
        score += w["material"] * self._material(board)
        score += w["position"] * self._piece_square(board)
        score += w["mobility"] * self._mobility(board)
        score += w["king_safety"] * self._king_safety(board)
        score += w["pawn_structure"] * self._pawn_structure(board)
        score += w["passers"] * self._passed_pawns(board)
        score += w["bishop_pair"] * self._bishop_pairs(board)
        score += w["center"] * self._center_control(board)
        score += w["development"] * self._development(board)
        score += w["rook_activity"] * self._rook_activity(board)
        score += w["initiative"] * self._initiative(board)
        return score

    # ------------------------------------------------------------------
    def _material(self, board: chess.Board) -> float:
        score = 0.0
        for sq, piece in board.piece_map().items():
            value = MATERIAL[piece.piece_type]
            score += value if piece.color == chess.WHITE else -value
        return score

    def _piece_square(self, board: chess.Board) -> float:
        endgame = self._is_endgame(board)
        score = 0.0
        for sq, piece in board.piece_map().items():
            table = _PST[piece.piece_type]
            if piece.piece_type == chess.KING and endgame:
                table = KING_ENDGAME_TABLE
            if piece.color == chess.BLACK:
                sq = chess.square_mirror(sq)
            val = table[sq]
            score += val if piece.color == chess.WHITE else -val
        return score

    def _is_endgame(self, board: chess.Board) -> bool:
        queens = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(
            board.pieces(chess.QUEEN, chess.BLACK))
        non_pawn = len(board.piece_map()) - len(board.pieces(chess.PAWN, chess.WHITE)) - len(
            board.pieces(chess.PAWN, chess.BLACK))
        return queens == 0 or non_pawn <= 6

    def _mobility(self, board: chess.Board) -> float:
        white = self._count_attacked(board, chess.WHITE)
        black = self._count_attacked(board, chess.BLACK)
        return white - black

    def _count_attacked(self, board: chess.Board, color: chess.Color) -> float:
        total = 0.0
        for sq, pc in board.piece_map().items():
            if pc.color != color:
                continue
            if pc.piece_type in (chess.KNIGHT, chess.BISHOP, chess.ROOK,
                                 chess.QUEEN):
                total += len(board.attacks(sq))
        return total

    def _king_safety(self, board: chess.Board) -> float:
        score = 0.0
        for color in (chess.WHITE, chess.BLACK):
            king_sq = board.king(color)
            if king_sq is None:
                continue
            sign = 1 if color == chess.WHITE else -1
            shield = 0
            f = chess.square_file(king_sq)
            r = chess.square_rank(king_sq)
            front_row = r + 1 if color == chess.WHITE else r - 1
            if 0 <= front_row <= 7:
                for df in (-1, 0, 1):
                    ff = f + df
                    if 0 <= ff < 8:
                        if board.piece_at(chess.square(ff, front_row)):
                            shield += 1
            castling = 10 if board.has_castling_rights(color) else 0
            central = -5 if f in (3, 4) and r in (3, 4) else 0
            score += sign * (shield * 8 + castling + central)
        return score

    def _pawn_structure(self, board: chess.Board) -> float:
        score = 0.0
        for color in (chess.WHITE, chess.BLACK):
            sign = 1 if color == chess.WHITE else -1
            files = [chess.square_file(sq) for sq in
                    board.pieces(chess.PAWN, color)]
            dup = sum(1 for df in range(8) if files.count(df) > 1)
            isolated = 0
            fset = set(files)
            for df in fset:
                if (df - 1) not in fset and (df + 1) not in fset:
                    isolated += 1
            score += sign * (-14 * dup - 12 * isolated)
        return score

    def _passed_pawns(self, board: chess.Board) -> float:
        score = 0.0
        for color in (chess.WHITE, chess.BLACK):
            sign = 1 if color == chess.WHITE else -1
            for sq in board.pieces(chess.PAWN, color):
                if self._is_passed(board, sq, color):
                    r = chess.square_rank(sq)
                    if color == chess.BLACK:
                        r = 7 - r
                    score += sign * (10 + 8 * r)
        return score

    def _is_passed(self, board: chess.Board, sq: int, color: chess.Color) -> bool:
        ff = chess.square_file(sq)
        srank = chess.square_rank(sq)
        files = {ff - 1, ff, ff + 1}
        for enemy_sq in board.pieces(chess.PAWN, not color):
            if chess.square_file(enemy_sq) not in files:
                continue
            erank = chess.square_rank(enemy_sq)
            if color == chess.WHITE and erank > srank:
                return False
            if color == chess.BLACK and erank < srank:
                return False
        return True

    def _bishop_pairs(self, board: chess.Board) -> float:
        score = 0.0
        for color in (chess.WHITE, chess.BLACK):
            light = 0
            dark = 0
            for sq in board.pieces(chess.BISHOP, color):
                if (chess.square_file(sq) + chess.square_rank(sq)) % 2 == 0:
                    light += 1
                else:
                    dark += 1
            if light > 0 and dark > 0:
                score += 30 if color == chess.WHITE else -30
        return score

    def _center_control(self, board: chess.Board) -> float:
        score = 0.0
        for c_sq in CENTER:
            if board.attackers(chess.WHITE, c_sq):
                score += 5
            if board.attackers(chess.BLACK, c_sq):
                score -= 5
            piece = board.piece_at(c_sq)
            if piece:
                score += 8 if piece.color == chess.WHITE else -8
        return score

    def _development(self, board: chess.Board) -> float:
        score = 0.0
        for color in (chess.WHITE, chess.BLACK):
            back = 0 if color == chess.WHITE else 7
            sign = 1 if color == chess.WHITE else -1
            for sq in board.pieces(chess.KNIGHT, color):
                if chess.square_rank(sq) != back:
                    score += sign * 10
            for sq in board.pieces(chess.BISHOP, color):
                if chess.square_rank(sq) != back:
                    score += sign * 8
        return score

    def _rook_activity(self, board: chess.Board) -> float:
        score = 0.0
        for color in (chess.WHITE, chess.BLACK):
            sign = 1 if color == chess.WHITE else -1
            for rk in board.pieces(chess.ROOK, color):
                f = chess.square_file(rk)
                own_pawn = any(
                    chess.square_file(sq) == f
                    for sq in board.pieces(chess.PAWN, color)
                )
                open_file = not any(
                    board.piece_at(chess.square(f, r))
                    for r in range(8)
                )
                if open_file:
                    score += sign * 12
                elif not own_pawn:
                    score += sign * 6
                else:
                    score += sign * 2
        return score

    def _initiative(self, board: chess.Board) -> float:
        return 1.0 if board.turn == chess.WHITE else -1.0