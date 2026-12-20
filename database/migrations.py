"""Ordered schema migrations. Each runs once, inside a transaction."""
from __future__ import annotations

import sqlite3

from models.profile import BUILTIN_PROFILES


def _v1(conn: sqlite3.Connection) -> None:
    schema = (
        """
        CREATE TABLE profiles (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            name           TEXT NOT NULL UNIQUE COLLATE NOCASE,
            normal_volume  REAL NOT NULL CHECK (normal_volume BETWEEN 0 AND 1),
            duck_volume    REAL NOT NULL CHECK (duck_volume BETWEEN 0 AND 1),
            boost_volume   REAL NOT NULL CHECK (boost_volume BETWEEN 0 AND 1),
            transition_ms  INTEGER NOT NULL CHECK (transition_ms BETWEEN 0 AND 5000),
            is_default     INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE profile_executables (
            profile_id  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
            executable  TEXT NOT NULL UNIQUE COLLATE NOCASE
        );
        CREATE TABLE settings (
            key    TEXT PRIMARY KEY,
            value  TEXT NOT NULL
        );
        """
    )
    for statement in schema.split(";"):
        if statement.strip():
            conn.execute(statement)
    for p in BUILTIN_PROFILES:
        cur = conn.execute(
            "INSERT INTO profiles(name, normal_volume, duck_volume, boost_volume, transition_ms, is_default)"
            " VALUES (?,?,?,?,?,?)",
            (p.name, p.normal_volume, p.duck_volume, p.boost_volume, p.transition_ms, int(p.is_default)),
        )
        conn.executemany(
            "INSERT INTO profile_executables(profile_id, executable) VALUES (?,?)",
            [(cur.lastrowid, exe) for exe in p.executables],
        )


MIGRATIONS = [_v1]


def migrate(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    current = row[0] if row else 0
    if row is None:
        conn.execute("INSERT INTO schema_version(version) VALUES (0)")
    for index, step in enumerate(MIGRATIONS, start=1):
        if index <= current:
            continue
        conn.execute("BEGIN IMMEDIATE")
        try:
            step(conn)
            conn.execute("UPDATE schema_version SET version = ?", (index,))
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
    return len(MIGRATIONS)
