"""The plugin's one data file: `/a0/usr/a0_pocket/pocket.db` (SQLite, standard library only).

All state that must last lives here, never in module memory: Agent Zero reloads every user plugin's
modules when any plugin changes. One connection per call, WAL mode, and a write that reads first
runs inside `BEGIN IMMEDIATE`, so two calls at the same time cannot both use one pairing code.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager

from usr.plugins.a0_pocket.helpers import setup

DB_NAME = "pocket.db"
SCHEMA_VERSION = "2"   # 2 (plugin 0.2.0): inbox.level; reply rows are no longer made

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices(
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  key_sha256 TEXT NOT NULL UNIQUE,
  created_at REAL NOT NULL,
  last_seen REAL,
  app_version TEXT,
  contract TEXT);
CREATE TABLE IF NOT EXISTS pair_codes(
  code_sha256 TEXT PRIMARY KEY,
  created_at REAL NOT NULL,
  expires_at REAL NOT NULL,
  used_at REAL,
  used_by TEXT);
CREATE TABLE IF NOT EXISTS attempts(bucket TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS attempts_bucket_at ON attempts(bucket, at);
CREATE TABLE IF NOT EXISTS calls(
  device_id TEXT NOT NULL,
  minute INTEGER NOT NULL,
  calls INTEGER NOT NULL,
  errors INTEGER NOT NULL,
  PRIMARY KEY(device_id, minute));
CREATE TABLE IF NOT EXISTS device_tz(device_id TEXT PRIMARY KEY, tz TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS inbox(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  context_id TEXT,
  task_uuid TEXT,
  title TEXT NOT NULL,
  preview TEXT NOT NULL,
  source_key TEXT NOT NULL,
  created_at REAL NOT NULL,
  read_at REAL,
  level TEXT,
  UNIQUE(device_id, source_key));
CREATE INDEX IF NOT EXISTS inbox_device ON inbox(device_id, id);
CREATE TABLE IF NOT EXISTS archived(context_id TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
  run_key TEXT PRIMARY KEY,
  task_uuid TEXT NOT NULL,
  context_id TEXT NOT NULL,
  title TEXT NOT NULL,
  started_at REAL NOT NULL,
  ended INTEGER NOT NULL);
"""


def _upgrade(con) -> None:
    """A data file made by plugin 0.1.x (schema 1) gets the inbox `level` column, and its `reply` rows
    go: plugin 0.2.0 shows only real alerts and task results (James, 2026-12-04). Two calls at once
    may both try; the second ALTER's "duplicate column" is the only error it forgives."""
    if con.execute("SELECT v FROM meta WHERE k='schema_version'").fetchone()[0] != "1":
        return
    try:
        con.execute("ALTER TABLE inbox ADD COLUMN level TEXT")
    except sqlite3.OperationalError as e:
        if "duplicate column" not in str(e):
            raise
    con.execute("DELETE FROM inbox WHERE kind='reply'")
    con.execute("UPDATE meta SET v=? WHERE k='schema_version'", (SCHEMA_VERSION,))


def db_path() -> str:
    return os.path.join(setup.data_dir(), DB_NAME)


@contextmanager
def connect(write: bool = False):
    """One connection for one call. `write=True` takes the write lock first (BEGIN IMMEDIATE) and
    commits at the end, or rolls back on an exception."""
    folder = setup.data_dir()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    con = sqlite3.connect(db_path(), timeout=5.0, isolation_level=None)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(SCHEMA)
        con.execute("INSERT OR IGNORE INTO meta(k, v) VALUES('schema_version', ?)", (SCHEMA_VERSION,))
        _upgrade(con)
        if write:
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
        else:
            yield con
    finally:
        con.close()
