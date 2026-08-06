"""Modelos de dados tipados do aplicativo de xadrez.

Estes dataclasses representam as entidades persistidas no SQLite e os
objetos usados entre os módulos do sistema.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, List, Optional


@dataclass
class GameRecord:
    """Registro completo de uma partida jogada contra a IA."""
    result: str               # '1-0', '0-1', '1/2-1/2'
    opening: str              # nome da abertura detectada
    pgn: str                  # partida completa em formato PGN
    white_name: str
    black_name: str
    human_color: str          # 'white' | 'black'
    level: int = 1
    date: str = field(default_factory=lambda: datetime.now().isoformat())
    accuracy: Optional[float] = None
    id: Optional[int] = None
    moves: List[str] = field(default_factory=list)
    time_per_move: List[float] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PlayerPattern:
    """Padrão de comportamento detectado no jogador humano."""
    pattern: str
    occurrences: int = 0
    success_rate: float = 0.0


@dataclass
class AdaptiveWeight:
    """Peso adaptativo de um recurso heurístico da avaliação."""
    feature: str
    weight: float


@dataclass
class GameAnalysis:
    """Resultado da análise pós-jogo de uma partida."""
    game_id: int
    advantage_curve: List[float] = field(default_factory=list)
    errors: List[dict] = field(default_factory=list)
    blunders: List[dict] = field(default_factory=list)
    best_moves: List[dict] = field(default_factory=list)
    detected_patterns: List[str] = field(default_factory=list)
    accuracy: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class MoveAnnotation:
    """Análise de um lance individual da partida."""
    move_number: int
    san: str
    player_color: str
    eval_before: float
    eval_after: float
    eval_delta: float
    classification: str  # 'best' | 'good' | 'inaccuracy' | 'mistake' | 'blunder'
    suggested: Optional[str] = None