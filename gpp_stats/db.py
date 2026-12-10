"""SQLite schema and connection helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshot (
  id          INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL,
  key         TEXT NOT NULL,
  fetched_at  TEXT NOT NULL,
  sha256      TEXT NOT NULL,
  body        TEXT NOT NULL,
  UNIQUE(kind, key, sha256)
);

CREATE TABLE IF NOT EXISTS fetch_log (
  id          INTEGER PRIMARY KEY,
  kind        TEXT NOT NULL,
  key         TEXT NOT NULL,
  status      TEXT NOT NULL,
  fetched_at  TEXT NOT NULL,
  note        TEXT
);

CREATE TABLE IF NOT EXISTS meeting (
  meeting_id  INTEGER PRIMARY KEY,
  tb_id       INTEGER,
  tb          TEXT,
  group_code  TEXT,
  type        TEXT,
  title       TEXT,
  short_title TEXT,
  start_date  TEXT,
  end_date    TEXT,
  location    TEXT,
  online      INTEGER,
  doc_count   INTEGER,
  cancelled   INTEGER DEFAULT 0,
  truncated   INTEGER DEFAULT 0,
  f2f_reported INTEGER,
  weight      REAL DEFAULT 1.0
);

CREATE TABLE IF NOT EXISTS person (
  person_id   INTEGER PRIMARY KEY,
  display     TEXT,
  first_seen  TEXT,
  last_seen   TEXT
);

CREATE TABLE IF NOT EXISTS org (
  org_id         INTEGER PRIMARY KEY,
  canonical_name TEXT NOT NULL,
  kind           TEXT
);

CREATE TABLE IF NOT EXISTS org_alias (
  alias_id      INTEGER PRIMARY KEY,
  raw_name_norm TEXT NOT NULL,
  org_id        INTEGER NOT NULL REFERENCES org(org_id),
  seen_count    INTEGER DEFAULT 0,
  source        TEXT
);

CREATE TABLE IF NOT EXISTS org_ownership (
  id                   INTEGER PRIMARY KEY,
  org_id               INTEGER NOT NULL REFERENCES org(org_id),
  version              INTEGER NOT NULL,
  ultimate_org_id      INTEGER,
  registration_country TEXT,
  owner_country        TEXT,
  worker_country       TEXT,
  method               TEXT NOT NULL,
  confidence           REAL NOT NULL,
  evidence_url         TEXT,
  decided_at           TEXT NOT NULL,
  decided_by           TEXT,
  UNIQUE(org_id, version)
);

CREATE TABLE IF NOT EXISTS attendance (
  participant_id      INTEGER PRIMARY KEY,
  person_id           INTEGER NOT NULL,
  meeting_id          INTEGER NOT NULL,
  hiring_org_id       INTEGER NOT NULL,
  representing_org_id INTEGER,
  role_raw            TEXT,
  role_class          TEXT,
  presence_type       INTEGER,
  presence_confirmed  INTEGER,
  registered_at       TEXT,
  confirmed_at        TEXT,
  registration_country TEXT,
  legacy_owner_country TEXT,
  resolution_version  INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_att_meeting ON attendance(meeting_id);
CREATE INDEX IF NOT EXISTS idx_att_person ON attendance(person_id);
CREATE INDEX IF NOT EXISTS idx_att_org ON attendance(hiring_org_id);
CREATE INDEX IF NOT EXISTS idx_own_org_version ON org_ownership(org_id, version);
"""


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    from .config import DEFAULT_DB

    path = Path(path) if path else DEFAULT_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    return con
