"""Camada de persistência em SQLite.

Responsabilidades:
- Criação do banco e migrations.
- CRUD de partidas (games).
- CRUD de padrões do jogador (player_patterns).
- CRUD de pesos adaptativos (adaptive_weights).
- Estatísticas agregadas do jogador.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from data.models import GameRecord


class Database:
    """Encapsula a conexão SQLite com segurança para threads."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            base = Path.home() / "chess_ai_app"
            base.mkdir(parents=True, exist_ok=True)
            db_path = base / "chess.db"
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self.migrate()

    # ------------------------------------------------------------------
    # Infraestrutura
    # ------------------------------------------------------------------
    @contextmanager
    def _cursor(self):
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
            finally:
                cur.close()

    def migrate(self) -> None:
        """Cria o schema caso ainda não exista."""
        with self._lock:
            self._conn.executescript(_SCHEMA)
            # Migrations simples baseadas em PRAGMA user_version
            version = self._conn.execute("PRAGMA user_version").fetchone()[0]
            if version < 1:
                self._conn.execute("PRAGMA user_version = 1")
            self._conn.commit()

    # ------------------------------------------------------------------
    # Jogos
    # ------------------------------------------------------------------
    def insert_game(self, game: GameRecord) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO games (date, result, opening, pgn, player_color, level, accuracy)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (game.date, game.result, game.opening, game.pgn,
                 getattr(game, "human_color", "white"), game.level, game.accuracy),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_game(self, game_id: int) -> Optional[sqlite3.Row]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM games WHERE id = ?", (game_id,)
            ).fetchone()
            return row

    def list_games(self, search: str = "", limit: int = 200) -> List[sqlite3.Row]:
        with self._lock:
            if search:
                like = f"%{search}%"
                rows = self._conn.execute(
                    """
                    SELECT * FROM games
                    WHERE pgn LIKE ? OR opening LIKE ? OR date LIKE ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (like, like, like, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM games ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            return rows

    def count_games(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM games").fetchone()[0])

    def stats(self) -> Dict[str, Any]:
        """Estatísticas gerais do jogador."""
        with self._lock:
            total = int(self._conn.execute("SELECT COUNT(*) FROM games").fetchone()[0])
            wins = int(self._conn.execute(
                "SELECT COUNT(*) FROM games WHERE result = '1-0' AND player_color = 'white'"
            ).fetchone()[0]) + int(self._conn.execute(
                "SELECT COUNT(*) FROM games WHERE result = '0-1' AND player_color = 'black'"
            ).fetchone()[0])
            losses = int(self._conn.execute(
                "SELECT COUNT(*) FROM games WHERE result = '0-1' AND player_color = 'white'"
            ).fetchone()[0]) + int(self._conn.execute(
                "SELECT COUNT(*) FROM games WHERE result = '1-0' AND player_color = 'black'"
            ).fetchone()[0])
            draws = total - wins - losses
            openings = self._conn.execute(
                """
                SELECT opening, COUNT(*) as c FROM games
                WHERE opening != '' GROUP BY opening ORDER BY c DESC LIMIT 10
                """
            ).fetchall()
            win_rate = (wins / total) if total else 0.0
            return {
                "total": total,
                "wins": wins,
                "losses": losses,
                "draws": draws,
                "win_rate": win_rate,
                "top_openings": [dict(r) for r in openings],
            }

    # ------------------------------------------------------------------
    # Padrões do jogador
    # ------------------------------------------------------------------
    def upsert_pattern(self, pattern: str, occurrences: int, success_rate: float) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO player_patterns (pattern, occurrences, success_rate)
                VALUES (?, ?, ?)
                ON CONFLICT(pattern) DO UPDATE SET
                    occurrences = excluded.occurrences,
                    success_rate = excluded.success_rate
                """,
                (pattern, occurrences, success_rate),
            )
            self._conn.commit()

    def bump_pattern(self, pattern: str, success: bool, delta: int = 1) -> None:
        """Incrementa um padrão registrado (ou cria com ocorrência inicial)."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM player_patterns WHERE pattern = ?", (pattern,)
            ).fetchone()
            if row is None:
                occ = delta
                rate = 1.0 if success else 0.0
                self._conn.execute(
                    "INSERT INTO player_patterns (pattern, occurrences, success_rate) VALUES (?, ?, ?)",
                    (pattern, occ, rate),
                )
            else:
                occ = row["occurrences"] + delta
                total_wins = round(row["success_rate"] * row["occurrences"]) + (1 if success else 0)
                rate = total_wins / occ
                self._conn.execute(
                    """UPDATE player_patterns SET occurrences = ?, success_rate = ? WHERE pattern = ?""",
                    (occ, rate, pattern),
                )
            self._conn.commit()

    def all_patterns(self) -> List[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(
                "SELECT * FROM player_patterns ORDER BY occurrences DESC"
            ).fetchall()

    def pattern_count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM player_patterns").fetchone()[0])

    # ------------------------------------------------------------------
    # Pesos adaptativos
    # ------------------------------------------------------------------
    def upsert_weight(self, feature: str, weight: float) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO adaptive_weights (feature, weight)
                VALUES (?, ?)
                ON CONFLICT(feature) DO UPDATE SET weight = excluded.weight
                """,
                (feature, weight),
            )
            self._conn.commit()

    def get_weights(self, defaults: Dict[str, float]) -> Dict[str, float]:
        """Retorna os pesos salvos, mesclados com os padrões."""
        result = dict(defaults)
        with self._lock:
            rows = self._conn.execute("SELECT * FROM adaptive_weights").fetchall()
        for r in rows:
            result[r["feature"]] = float(r["weight"])
        return result

    def set_default_weights(self, defaults: Dict[str, float]) -> None:
        """Garante que todos os pesos padrão existam no banco."""
        with self._lock:
            for feature, w in defaults.items():
                self._conn.execute(
                    "INSERT OR IGNORE INTO adaptive_weights (feature, weight) VALUES (?, ?)",
                    (feature, w),
                )
            self._conn.commit()

    def profile_name(self) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = 'player_name'"
            ).fetchone()
            return row["value"] if row else "Jogador"

    def set_profile_name(self, name: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('player_name', ?)",
                (name,),
            )
            self._conn.commit()

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
            self._conn.commit()

    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else default


_SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    result TEXT NOT NULL,
    opening TEXT DEFAULT '',
    pgn TEXT DEFAULT '',
    player_color TEXT DEFAULT 'white',
    level TEXT DEFAULT '1',
    accuracy REAL
);

CREATE TABLE IF NOT EXISTS player_patterns (
    pattern TEXT PRIMARY KEY,
    occurrences INTEGER DEFAULT 0,
    success_rate REAL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS adaptive_weights (
    feature TEXT PRIMARY KEY,
    weight REAL DEFAULT 1.0
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT DEFAULT ''
);
"""