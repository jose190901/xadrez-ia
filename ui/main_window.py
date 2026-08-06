"""Janela principal do aplicativo de xadrez com IA adaptativa."""
from __future__ import annotations

from typing import List, Optional

import chess

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QListWidget, QMainWindow, QPushButton,
    QSplitter, QVBoxLayout, QWidget,
)

from data.database import Database
from engine.chess_engine import GameSession
from ui.board_widget import BoardWidget
from ui.dialogs import NewGameDialog, PromotionDialog
from assets.sounds import SoundManager

_DIFFICULTY = {1: "Iniciante", 2: "Casual", 3: "Intermediario",
               4: "Forte", 5: "Especialista"}


class AiThread(QThread):
    """Roda escolha de lance da IA fora da thread de UI."""

    finished_move = Signal(object)

    def __init__(self, session: GameSession, parent=None) -> None:
        super().__init__(parent)
        self.session = session

    def run(self) -> None:
        mv = self.session.ai_move()
        self.finished_move.emit(mv)


class AnalysisThread(QThread):
    """Roda análise pós-jogo em segundo plano."""

    finished_analysis = Signal(object)

    def __init__(self, analyzer, pgn: str, color: str, moves=None,
                 times=None, parent=None) -> None:
        super().__init__(parent)
        self.analyzer = analyzer
        self.pgn = pgn
        self.color = color
        self.moves = moves or []
        self.times = times or []

    def run(self) -> None:
        result = self.analyzer.analyze(self.pgn, self.color)
        try:
            from analysis.pattern_analyzer import PatternAnalyzer
            result.detected_patterns = PatternAnalyzer().analyze(
                self.pgn, self.moves, self.times)
        except Exception:
            pass
        self.finished_analysis.emit(result)


class EvalBar(QWidget):
    """Barra vertical de avaliação da posição."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.score = 0.0
        self.setMinimumWidth(28)
        self.setMaximumWidth(28)

    def set_score(self, score: float) -> None:
        self.score = max(-1000.0, min(1000.0, score))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        h = self.height()
        w = self.width()
        white_frac = 0.5 + self.score / 2000.0
        white_frac = max(0.02, min(0.98, white_frac))
        white_h = int(h * white_frac)
        painter.fillRect(0, 0, w, white_h, QColor(245, 245, 245))
        painter.fillRect(0, white_h, w, h - white_h, QColor(40, 40, 40))
        painter.end()


class MainWindow(QMainWindow):
    """Janela principal: tabuleiro, painel lateral, histórico."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Xadrez com IA Adaptativa")
        self.resize(1000, 700)
        self.db = Database()
        self.session: Optional[GameSession] = None
        self.ai_thread: Optional[AiThread] = None
        self.analysis_thread: Optional[AnalysisThread] = None
        self._ai_active = False
        self._last_ply = 0
        self.sound = SoundManager()

        self._build_ui()
        self.new_game(3, "white")
        self.refresh_stats()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        splitter = QSplitter(Qt.Horizontal)
        root.addWidget(splitter)

        board_panel = QWidget()
        bp_layout = QVBoxLayout(board_panel)
        top = QHBoxLayout()
        self.status_label = QLabel("")
        top.addWidget(self.status_label)
        top.addStretch()
        bp_layout.addLayout(top)

        self.board = BoardWidget()
        self.board.move_requested.connect(self.on_human_move)
        bp_layout.addWidget(self.board, 1)

        bp_layout.addLayout(self._controls())

        splitter.addWidget(board_panel)

        side = QWidget()
        side_layout = QVBoxLayout(side)
        eval_row = QHBoxLayout()
        self.eval_bar = EvalBar()
        eval_row.addWidget(self.eval_bar)
        eval_row.addWidget(QLabel("Vantagem"))
        eval_row.addStretch()
        side_layout.addLayout(eval_row)

        self.score_label = QLabel("Avaliação: 0.0")
        side_layout.addWidget(self.score_label)
        side_layout.addWidget(QLabel("Lances:"))
        self.move_list = QListWidget()
        self.move_list.currentRowChanged.connect(self.on_move_selected)
        side_layout.addWidget(self.move_list, 1)

        self.analysis_button = QPushButton("Análise da partida")
        self.analysis_button.clicked.connect(self.run_analysis)
        self.analysis_button.setEnabled(False)
        side_layout.addWidget(self.analysis_button)

        stats_group = QWidget()
        stats_layout = QVBoxLayout(stats_group)
        stats_layout.addWidget(QLabel("Estatísticas:"))
        self.stats_label = QLabel("")
        stats_layout.addWidget(self.stats_label)
        side_layout.addWidget(stats_group)

        splitter.addWidget(side)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)

    def _controls(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.new_button = QPushButton("Nova partida")
        self.new_button.clicked.connect(self.on_new_game)
        row.addWidget(self.new_button)

        row.addWidget(QLabel("Nível:"))
        self.level_combo = QComboBox()
        self.level_combo.addItems([_DIFFICULTY[i] for i in range(1, 6)])
        self.level_combo.setCurrentIndex(2)
        self.level_combo.currentIndexChanged.connect(self.on_level_changed)
        row.addWidget(self.level_combo)

        self.undo_button = QPushButton("Desfazer")
        self.undo_button.clicked.connect(self.on_undo)
        row.addWidget(self.undo_button)

        self.flip_button = QPushButton("Virar")
        self.flip_button.clicked.connect(self.on_flip)
        row.addWidget(self.flip_button)
        return row

    # ------------------------------------------------------------------
    # Controle de partida
    # ------------------------------------------------------------------
    def new_game(self, level: int = 3, color: str = "white") -> None:
        if self.ai_thread and self.ai_thread.isRunning():
            self.ai_thread.wait(100)
        self._ai_active = False
        self._last_ply = 0
        self.session = GameSession(human_color=color, level=level,
                                   db_path=self.db.db_path)
        self.board.set_board(self.session.board,
                             flip=(color == "black"))
        self.move_list.clear()
        self.score_label.setText("Avaliação: 0.0")
        self.eval_bar.set_score(0.0)
        self.analysis_button.setEnabled(False)
        self.sound.play("start")
        self.update_status()
        self.maybe_ai_move()

    def on_new_game(self) -> None:
        dlg = NewGameDialog(self, current_name=self.db.profile_name())
        if dlg.exec():
            if dlg.player_name:
                self.db.set_profile_name(dlg.player_name)
            self.new_game(dlg.level, dlg.color)

    def on_level_changed(self, index: int) -> None:
        if self.session:
            self.session.level = index + 1

    def on_flip(self) -> None:
        if self.session:
            self.board.flipped = not self.board.flipped
            self.board.update()

    def on_undo(self) -> None:
        if not self.session:
            return
        if self._ai_active:
            return
        s = self.session
        undo_plies = 1 if s.human_plays else 2
        for _ in range(undo_plies):
            if s.board.move_stack:
                s.board.pop()
                if s.moves:
                    s.moves.pop()
                    if s.times and not s.human_plays:
                        s.times.pop()
                if s.move_kinds:
                    s.move_kinds.pop()
        self._last_ply = len(s.board.move_stack)
        self.sync_board()
        self.maybe_ai_move()

    # ------------------------------------------------------------------
    def maybe_ai_move(self) -> None:
        if not self.session:
            return
        if self.session.is_over:
            self.on_game_over()
            return
        if not self.session.human_plays and not self._ai_active:
            self._ai_active = True
            self.status_label.setText("IA pensando...")
            self.ai_thread = AiThread(self.session)
            self.ai_thread.finished_move.connect(self.on_ai_done)
            self.ai_thread.start()
        elif self.session.human_plays:
            self.session.start_human_timer()

    def on_ai_done(self, mv) -> None:
        self._ai_active = False
        self.sync_board()
        self.maybe_ai_move()

    def on_human_move(self, mv: chess.Move) -> None:
        if not self.session or self._ai_active:
            return
        if not self.session.human_plays:
            return
        self.board.selected = None
        self.board.legal_targets = set()
        if mv.promotion:
            dlg = PromotionDialog(self)
            if not dlg.exec():
                self.board.update()
                return
            mv = chess.Move(mv.from_square, mv.to_square,
                            promotion={"q": chess.QUEEN, "r": chess.ROOK,
                                       "b": chess.BISHOP, "n": chess.KNIGHT}
                            [dlg.choosed])
        if self.session.human_move(mv):
            self.sync_board()
            self.maybe_ai_move()

    # ------------------------------------------------------------------
    def sync_board(self) -> None:
        if not self.session:
            return
        s = self.session
        self.board.set_board(s.board, flip=(s.human_color == "black"))
        if s.board.move_stack:
            self.board.last_move = s.board.move_stack[-1]
            if len(s.board.move_stack) > self._last_ply:
                mv = s.board.move_stack[-1]
                piece = s.board.piece_at(mv.to_square)
                if piece is not None:
                    self.board.animate(piece.color, piece.piece_type,
                                       mv.from_square, mv.to_square)
                self._last_ply = len(s.board.move_stack)
                self._on_move_sound(s)
        score = self.current_eval()
        self.score_label.setText(f"Avaliação: {score:+.1f}")
        self.eval_bar.set_score(score)
        self._update_moves()
        self.update_status()

    def _on_move_sound(self, s: GameSession) -> None:
        kind = s.move_kinds[-1] if s.move_kinds else "move"
        self.sound.play(kind)

    def current_eval(self) -> float:
        if not self.session:
            return 0.0
        s = self.session
        if s.board.is_checkmate():
            return -1000.0 if s.board.turn == chess.WHITE else 1000.0
        if s.board.is_game_over():
            return 0.0
        from engine.evaluation import Evaluator
        return Evaluator().evaluate(s.board)

    def update_status(self) -> None:
        if not self.session:
            return
        s = self.session
        if s.is_over:
            r = s.result()
            name = self.db.profile_name()
            if r == "1/2-1/2":
                self.status_label.setText("Empate")
            elif (r == "1-0" and s.human_color == "white") or \
                 (r == "0-1" and s.human_color == "black"):
                self.status_label.setText(f"{name} venceu!")
            else:
                self.status_label.setText("IA venceu")
        else:
            turn = "Brancas" if s.board.turn == chess.WHITE else "Pretas"
            who = "jogam" if s.human_plays else "IA joga"
            self.status_label.setText(f"{turn}: {who}")

    def _update_moves(self) -> None:
        if not self.session:
            return
        rows = []
        mv = self.session.moves
        for i in range(0, len(mv), 2):
            white = mv[i]
            black = mv[i + 1] if i + 1 < len(mv) else ""
            rows.append(f"{i // 2 + 1}. {white}  {black}")
        self.move_list.clear()
        self.move_list.addItems(rows)

    def on_move_selected(self, row: int) -> None:
        if not self.session or row < 0:
            return
        # avança para a posição do lance selecionado (visual)
        n = row * 2 + 1
        self.move_list.setCurrentRow(row)
        if n <= len(self.session.moves):
            self.status_label.setText(
                f"Lance {n}: {self.session.moves[n - 1]}")

    # ------------------------------------------------------------------
    def on_game_over(self) -> None:
        if not self.session:
            return
        s = self.session
        self.update_status()
        if self.session.move_kinds:
            self._last_ply = 0  # impede som de movimento no fim
        self._play_end_sound()
        record = s.finish()
        if record:
            self.analysis_button.setEnabled(True)
            self.refresh_stats()

    def _play_end_sound(self) -> None:
        if not self.session:
            return
        r = self.session.result()
        name = self.db.profile_name()
        if r == "1/2-1/2":
            self.sound.play("draw")
        elif (r == "1-0" and self.session.human_color == "white") or \
             (r == "0-1" and self.session.human_color == "black"):
            self.sound.play("win")
        else:
            self.sound.play("lose")

    def refresh_stats(self) -> None:
        stats = self.db.stats()
        text = (f"Partidas: {stats['total']}\n"
                f"Vitórias: {stats['wins']}\n"
                f"Derrotas: {stats['losses']}\n"
                f"Empates: {stats['draws']}\n"
                f"Taxa de vitória: {stats['win_rate'] * 100:.0f}%")
        openings = stats["top_openings"]
        if openings:
            text += "\nAberturas:\n" + "\n".join(
                f"  {o['opening']} ({o['c']}x)" for o in openings[:4])
        self.stats_label.setText(text)

    def run_analysis(self) -> None:
        if not self.session or self.analysis_thread and \
                self.analysis_thread.isRunning():
            return
        from analysis.game_review import GameAnalyzer
        self.analysis_button.setEnabled(False)
        self.status_label.setText("Analisando partida...")
        analyzer = GameAnalyzer(depth=3, time_per_position=0.5)
        self.analysis_thread = AnalysisThread(
            analyzer, self.session.pgn(), self.session.human_color,
            self.session.moves, self.session.times, self)
        self.analysis_thread.finished_analysis.connect(
            self.show_analysis)
        self.analysis_thread.start()

    def show_analysis(self, analysis) -> None:
        self.analysis_button.setEnabled(True)
        self.status_label.setText("Análise concluída")
        if analysis.accuracy > 0 or analysis.errors:
            msg = (f"Precisão: {analysis.accuracy:.0f}%\n"
                   f"Erros: {len(analysis.errors)}\n"
                   f"Blunders: {len(analysis.blunders)}")
            if analysis.errors:
                msg += "\n\nLances problemáticos:\n"
                for e in analysis.errors[:6]:
                    msg += (f"  {e['move_number']}.{e['san']} "
                            f"({e['classification']}, delta "
                            f"{e['eval_delta']:+.0f})")
            if analysis.best_moves:
                msg += "\n\nMelhores lances:\n"
                for b in analysis.best_moves[:6]:
                    msg += f"  {b['move_number']}.{b['san']}"
            if analysis.detected_patterns:
                msg += "\n\nPadrões de jogo:\n"
                for p in analysis.detected_patterns[:5]:
                    msg += f"  - {p}"
            self.move_list.clear()
            self.move_list.addItem(msg)
        else:
            self.status_label.setText(
                "Sem dados suficientes para análise")