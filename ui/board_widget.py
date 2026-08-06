"""Tabuleiro gráfico com PySide6: drag & drop e destaque de lances.

Desenha o tabuleiro com as peças usando glifos Unicode (estilo
internacional). Suporta:
- seleção por clique (primeiro clique seleciona, segundo executa);
- arrastar e soltar (drag & drop) de peças;
- destaque de casa selecionada, lances legais e último lance jogado;
- emissão de sinal `move_requested` para a camada de jogo.
"""
from __future__ import annotations

from typing import List, Optional, Set

import chess

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

LIGHT_COLOR = QColor(240, 217, 181)
DARK_COLOR = QColor(181, 136, 99)
SELECT_COLOR = QColor(255, 236, 120)
MOVE_DOT_COLOR = QColor(60, 130, 60, 140)
LAST_MOVE_COLOR = QColor(255, 210, 90)
CHECK_COLOR = QColor(255, 80, 80)

_GLYPHS = {
    chess.KING: {"white": "\u2654", "black": "\u265A"},
    chess.QUEEN: {"white": "\u2655", "black": "\u265B"},
    chess.ROOK: {"white": "\u2656", "black": "\u265C"},
    chess.BISHOP: {"white": "\u2657", "black": "\u265D"},
    chess.KNIGHT: {"white": "\u2658", "black": "\u265E"},
    chess.PAWN: {"white": "\u2659", "black": "\u265F"},
}


class BoardWidget(QWidget):
    """Widget do tabuleiro."""

    move_requested = Signal(object)   # chess.Move
    square_clicked = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.board = chess.Board()
        self.flipped = False
        self.selected: Optional[int] = None
        self.legal_targets: Set[int] = set()
        self.last_move: Optional[chess.Move] = None
        self._drag_from: Optional[int] = None
        self._drag_off = None
        self._pixmap_cache: dict = {}
        self.setMinimumSize(320, 320)
        self.setMouseTracking(True)

    # ------------------------------------------------------------------
    def set_board(self, board: chess.Board, flip: bool = False) -> None:
        self.board = board
        self.flipped = flip
        self.selected = None
        self.legal_targets = set()
        self.update()

    def set_last_move(self, mv: Optional[chess.Move]) -> None:
        self.last_move = mv
        self.update()

    def clear_selection(self) -> None:
        self.selected = None
        self.legal_targets = set()
        self.update()

    # ------------------------------------------------------------------
    def square_at(self, pos) -> Optional[int]:
        w = self.width()
        h = self.height()
        size = min(w, h)
        x0 = (w - size) // 2
        y0 = (h - size) // 2
        if not (x0 <= pos.x() < x0 + size and y0 <= pos.y() < y0 + size):
            return None
        col = int((pos.x() - x0) * 8 // size)
        row = int((pos.y() - y0) * 8 // size)
        if self.flipped:
            file = col
            rank = row
        else:
            file = col
            rank = 7 - row
        return chess.square(file, rank)

    def rect_for_square(self, sq: int):
        w = self.width()
        h = self.height()
        size = min(w, h)
        x0 = (w - size) // 2
        y0 = (h - size) // 2
        cell = size / 8.0
        file = chess.square_file(sq)
        rank = chess.square_rank(sq)
        if self.flipped:
            col = file
            row = rank
        else:
            col = file
            row = 7 - rank
        return (x0 + col * cell, y0 + row * cell, cell, cell)

    # ------------------------------------------------------------------
    def _handle_click(self, sq: Optional[int]) -> None:
        if sq is None:
            self.clear_selection()
            return
        piece = self.board.piece_at(sq)
        if self.selected is not None:
            if sq in self.legal_targets:
                self.move_requested.emit(self._build_move(self.selected, sq))
                return
            self.selected = None
            self.legal_targets = set()
        if piece is not None:
            self.selected = sq
            self.legal_targets = {
                m.to_square for m in self.board.legal_moves
                if m.from_square == sq
            }
        self.update()

    def _build_move(self, from_sq: int, to_sq: int) -> chess.Move:
        piece = self.board.piece_at(from_sq)
        promotion = None
        if piece is not None and piece.piece_type == chess.PAWN:
            rank = chess.square_rank(to_sq)
            if (piece.color == chess.WHITE and rank == 7) or \
               (piece.color == chess.BLACK and rank == 0):
                promotion = chess.QUEEN
        mv = chess.Move(from_sq, to_sq, promotion=promotion)
        if mv in self.board.legal_moves:
            return mv
        for promo in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            mv = chess.Move(from_sq, to_sq, promotion=promo)
            if mv in self.board.legal_moves:
                return mv
        return chess.Move(from_sq, to_sq)

    # ------------------------------------------------------------------
    # Eventos de mouse (clique + drag & drop)
    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.LeftButton:
            return
        sq = self.square_at(event.position())
        if sq is not None and self.board.piece_at(sq) is not None:
            self._drag_from = sq
        self._handle_click(sq)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self._drag_off = event.position()
            self.update()
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self._drag_from = None
            self._drag_off = None
            sq = self.square_at(event.position())
            if sq is not None:
                self._handle_click(sq)
        event.accept()

    # ------------------------------------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        size = min(w, h)
        x0 = (w - size) // 2
        y0 = (h - size) // 2
        cell = size / 8.0

        font = QFont()
        font.setPixelSize(int(cell * 0.9))
        painter.setFont(font)

        for sq in chess.SQUARES:
            file = chess.square_file(sq)
            rank = chess.square_rank(sq)
            if self.flipped:
                col, row = file, rank
            else:
                col, row = file, 7 - rank
            x = x0 + col * cell
            y = y0 + row * cell
            is_dark = (file + rank) % 2 == 1
            painter.fillRect(x, y, cell, cell,
                             DARK_COLOR if is_dark else LIGHT_COLOR)

            if self.last_move and sq in (self.last_move.from_square,
                                         self.last_move.to_square):
                painter.fillRect(x, y, cell, cell, LAST_MOVE_COLOR)
            if sq == self.selected:
                painter.fillRect(x, y, cell, cell, SELECT_COLOR)

            piece = self.board.piece_at(sq)
            if piece is not None:
                color = "white" if piece.color == chess.WHITE else "black"
                glyph = _GLYPHS[piece.piece_type][color]
                painter.setPen(QColor(30, 30, 30))
                painter.drawText(x, y, cell, cell, Qt.AlignCenter, glyph)
            elif sq in self.legal_targets:
                painter.setBrush(MOVE_DOT_COLOR)
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(x + cell * 0.35, y + cell * 0.35,
                                    cell * 0.3, cell * 0.3)
        painter.end()