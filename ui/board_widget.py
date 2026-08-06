"""Tabuleiro com peças SVG estilo Lichess e mover suave.

Renderiza as peças (Python-Qt SVG) em vez de glifos Unicode, destaca
lances legais / último lance / seleção, e anima o deslocamento da peça
jogada (move interpolation) ao longo do tempo.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Dict, Optional, Tuple

import chess

from PySide6.QtCore import Qt, QPointF, QSizeF, Signal, QVariantAnimation
from PySide6.QtGui import (
    QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

LIGHT_COLOR = QColor(240, 217, 181)
DARK_COLOR = QColor(181, 136, 99)
SELECT_COLOR = QColor(255, 236, 120)
MOVE_DOT_COLOR = QColor(60, 130, 60, 140)
LAST_MOVE_COLOR = QColor(255, 210, 90, 150)
CHECK_COLOR = QColor(255, 80, 80)

_PIECE_NAMES = {
    (chess.WHITE, chess.KING): "wK",
    (chess.WHITE, chess.QUEEN): "wQ",
    (chess.WHITE, chess.ROOK): "wR",
    (chess.WHITE, chess.BISHOP): "wB",
    (chess.WHITE, chess.KNIGHT): "wN",
    (chess.WHITE, chess.PAWN): "wP",
    (chess.BLACK, chess.KING): "bK",
    (chess.BLACK, chess.QUEEN): "bQ",
    (chess.BLACK, chess.ROOK): "bR",
    (chess.BLACK, chess.BISHOP): "bB",
    (chess.BLACK, chess.KNIGHT): "bN",
    (chess.BLACK, chess.PAWN): "bP",
}


def _find_dir() -> str:
    base = Path(getattr(sys, "_MEIPASS", ""))
    here = Path(__file__).resolve().parent
    for cand in (base / "assets/pieces", here / "pieces",
                 here.parent / "assets/pieces", Path("assets/pieces")):
        if (cand / "wP.svg").exists():
            return str(cand)
    return str(here.parent / "assets/pieces")


class BoardWidget(QWidget):
    """Widget do tabuleiro com peças SVG e animação."""

    move_requested = Signal(object)
    square_clicked = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.board = chess.Board()
        self.flipped = False
        self.selected: Optional[int] = None
        self.legal_targets: set = set()
        self.last_move: Optional[chess.Move] = None
        self._drag_from: Optional[int] = None
        self._drag_off: Optional[bool] = None

        self._svg_dir = _find_dir()
        self._renderers: Dict[Tuple, QSvgRenderer] = {}
        self._pixmap_cache: Dict[Tuple[int, Optional[Tuple]], QPixmap] = {}

        # animação de deslocamento da peça
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_anim_value)
        self._anim.finished.connect(self._on_anim_finished)
        self._anim_data: Optional[Tuple[int, int]] = None  # (from, to)

        self.setMinimumSize(320, 320)
        self.setMouseTracking(True)

    # ------------------------------------------------------------------
    def set_board(self, board: chess.Board, flip: bool = False) -> None:
        self.board = board
        self.flipped = flip
        self.selected = None
        self.legal_targets = set()
        self.update()

    def animate(self, color: chess.Color, ptype: int, from_sq: int,
                to_sq: int) -> None:
        self._start_anim(color, ptype, from_sq, to_sq)

    def _start_anim(self, color, ptype, from_sq, to_sq) -> None:
        self._anim_data = (from_sq, to_sq)
        self._anim_color = color
        self._anim_ptype = ptype
        self._anim.stop()
        self._anim.start()

    def _on_anim_value(self, v) -> None:
        self._anim_t = float(v)
        self.update()

    def _on_anim_finished(self) -> None:
        self._anim_data = None
        self.update()

    # ------------------------------------------------------------------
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
            file, rank = col, row
        else:
            file, rank = col, 7 - row
        return chess.square(file, rank)

    def _center(self, sq: int) -> Tuple[float, float]:
        w, h = self.width(), self.height()
        size = min(w, h)
        x0, y0 = (w - size) // 2, (h - size) // 2
        cell = size / 8.0
        f, r = chess.square_file(sq), chess.square_rank(sq)
        if self.flipped:
            col, row = f, r
        else:
            col, row = f, 7 - r
        return (x0 + col * cell + cell / 2, y0 + row * cell + cell / 2)

    # ------------------------------------------------------------------
    # Renderização de peças SVG
    # ------------------------------------------------------------------
    def _renderer(self, color, ptype) -> QSvgRenderer:
        key = (color, ptype)
        if key not in self._renderers:
            name = _PIECE_NAMES[key]
            path = Path(self._svg_dir) / f"{name}.svg"
            try:
                renderer = QSvgRenderer(str(path))
            except Exception:
                renderer = None
            self._renderers[key] = renderer
        return self._renderers[key]

    def _pixmap(self, color, ptype, cell: int) -> Optional[QPixmap]:
        key = (cell, (color, ptype))
        if key in self._pixmap_cache:
            return self._pixmap_cache[key]
        renderer = self._renderer(color, ptype)
        if renderer is None:
            return None
        pm = QPixmap(cell, cell)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        renderer.render(painter)
        painter.end()
        self._pixmap_cache[key] = pm
        return pm

    # ------------------------------------------------------------------
    # Eventos de mouse
    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.LeftButton:
            return
        sq = self.square_at(event.position())
        if sq is not None and self.board.piece_at(sq) is not None:
            self._drag_from = sq
        self._handle_click(sq)
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_from is not None:
            self._drag_from = None
            self._drag_off = None
            sq = self.square_at(event.position())
            if sq is not None:
                self._handle_click(sq)
        event.accept()

    def _handle_click(self, sq: Optional[int]) -> None:
        if sq is None:
            self.clear_selection()
            return
        if self.selected is not None:
            if sq in self.legal_targets:
                self.move_requested.emit(self._build_move(self.selected, sq))
                return
            self.selected = None
            self.legal_targets = set()
        piece = self.board.piece_at(sq)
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
        base = chess.Move(from_sq, to_sq, promotion=promotion)
        if base in self.board.legal_moves:
            return base
        for promo in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN):
            base = chess.Move(from_sq, to_sq, promotion=promo)
            if base in self.board.legal_moves:
                return base
        return chess.Move(from_sq, to_sq)

    # ------------------------------------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        size = min(w, h)
        x0, y0 = (w - size) // 2, (h - size) // 2
        cell = size / 8.0
        icsize = int(cell)

        for sq in chess.SQUARES:
            file, rank = chess.square_file(sq), chess.square_rank(sq)
            col, row = (file, rank) if self.flipped else (file, 7 - rank)
            x, y = x0 + col * cell, y0 + row * cell
            is_dark = (file + rank) % 2 == 1
            painter.fillRect(x, y, cell, cell,
                             DARK_COLOR if is_dark else LIGHT_COLOR)
            if self.last_move and sq in (self.last_move.from_square,
                                         self.last_move.to_square):
                painter.fillRect(x, y, cell, cell, LAST_MOVE_COLOR)
            if sq == self.selected:
                painter.fillRect(x, y, cell, cell, SELECT_COLOR)

        animating_to = self._anim_data[1] if self._anim_data else None

        for sq in chess.SQUARES:
            piece = self.board.piece_at(sq)
            if piece is None:
                continue
            if sq == animating_to and self._anim_data:
                continue  # peça animada é desenhada em posição interpolada

            f, r = chess.square_file(sq), chess.square_rank(sq)
            col, row = (f, r) if self.flipped else (f, 7 - r)
            x, y = x0 + col * cell, y0 + row * cell
            pm = self._pixmap(piece.color, piece.piece_type, icsize)
            if pm is not None:
                painter.drawPixmap(int(x), int(y), pm)
            else:
                painter.drawText(x, y, cell, cell, Qt.AlignCenter,
                                 "@" if piece.color else "#")

        # destaque de destinos legais (na casa onde não há peça)
        if animating_to is None:
            for sq in self.legal_targets:
                if self.board.piece_at(sq) is not None:
                    continue
                cx, cy = self._center(sq)
                painter.setBrush(MOVE_DOT_COLOR)
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(QPointF(cx - cell * 0.15,
                                            cy - cell * 0.15),
                                    cell * 0.15, cell * 0.15)

        # desenha a peça em movimento (animação)
        if self._anim_data and hasattr(self, "_anim_t"):
            fx, fy = self._center(self._anim_data[0])
            tx, ty = self._center(self._anim_data[1])
            t = getattr(self, "_anim_t", 0.0)
            t = max(0.0, min(1.0, t))
            ease = 0.5 - 0.5 * math.cos(t * math.pi)
            px = fx + (tx - fx) * ease
            py = fy + (ty - fy) * ease
            pm = self._pixmap(getattr(self, "_anim_color"),
                              getattr(self, "_anim_ptype"), icsize)
            if pm is not None:
                painter.drawPixmap(int(px - cell / 2), int(py - cell / 2), pm)

        painter.end()


def _find_dir() -> str:
    base = Path(getattr(sys, "_MEIPASS", ""))
    here = Path(__file__).resolve().parent
    for cand in (base / "assets/pieces", here / "pieces",
                 here.parent / "assets/pieces", Path("assets/pieces")):
        if (cand / "wP.svg").exists():
            return str(cand)
    return str(here.parent / "assets/pieces")