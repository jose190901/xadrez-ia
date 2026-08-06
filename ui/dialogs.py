"""Caixas de diálogo: promoção de peão, perfil, configurações de jogo."""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QPushButton, QVBoxLayout,
)


class PromotionDialog(QDialog):
    """Diálogo para escolher peça da promoção."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Promoção")
        self.choosed = "q"
        self.resize(300, 120)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Promover para:"))
        self.combo = QComboBox()
        self.combo.addItems(["Dama", "Torre", "Bispo", "Cavalo"])
        layout.addWidget(self.combo)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.accepted.connect(self._accept)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        self.choosed = ["q", "r", "b", "n"][self.combo.currentIndex()]
        self.accept()


class NewGameDialog(QDialog):
    """Configuração de nova partida: cor, nível, nome."""

    def __init__(self, parent=None, current_name: str = "Jogador") -> None:
        super().__init__(parent)
        self.setWindowTitle("Nova Partida")
        self.color: str = "white"
        self.level: int = 3
        self.player_name: str = current_name
        self.resize(360, 200)

        form = QFormLayout()
        self.color_combo = QComboBox()
        self.color_combo.addItems(["Brancas", "Pretas"])
        form.addRow("Cor do jogador:", self.color_combo)

        self.level_combo = QComboBox()
        self.level_combo.addItems([
            "1 - Iniciante", "2 - Casual", "3 - Intermediario",
            "4 - Forte", "5 - Especialista",
        ])
        self.level_combo.setCurrentIndex(2)
        form.addRow("Nivel da IA:", self.level_combo)

        self.name_edit = None
        from PySide6.QtWidgets import QLineEdit
        self.name_edit = QLineEdit(self.player_name)
        form.addRow("Seu nome:", self.name_edit)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        self.color = "white" if self.color_combo.currentIndex() == 0 else "black"
        self.level = self.level_combo.currentIndex() + 1
        if self.name_edit is not None and self.name_edit.text().strip():
            self.player_name = self.name_edit.text().strip()
        self.accept()