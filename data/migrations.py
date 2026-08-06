"""Migrations do banco de dados.

Usa PRAGMA user_version para versionar o schema e aplicar alterações
incrementais sem destruir dados existentes.
"""
from __future__ import annotations

import sqlite3
from typing import List

MIGRATIONS: List[str] = [
    # versão 1 — schema inicial
    """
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
    """,
]


def run_migrations(conn: sqlite3.Connection) -> None:
    """Aplica todas as migrations pendentes."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for i, sql in enumerate(MIGRATIONS, start=1):
        if i > version:
            conn.executescript(sql)
            conn.execute(f"PRAGMA user_version = {i}")
    conn.commit()