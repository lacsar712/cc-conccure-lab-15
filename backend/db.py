# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("CONCCURE_DATA") or "/data")
DB_PATH = DATA / "conccure.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS cast_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cast_no TEXT NOT NULL,
  mix TEXT NOT NULL,
  cubes REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS demold_mark(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  demold_no TEXT NOT NULL,
  cast_no TEXT NOT NULL,
  mark_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS std_pool(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pool_no TEXT NOT NULL,
  demold_no TEXT NOT NULL,
  pool_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS field_cure(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  field_no TEXT NOT NULL,
  pool_no TEXT NOT NULL,
  site_c REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS break_test(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  break_no TEXT NOT NULL,
  field_no TEXT NOT NULL,
  kn REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS strength_grade(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  grade_no TEXT NOT NULL,
  break_no TEXT NOT NULL,
  mpa REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS age_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  age_no TEXT NOT NULL,
  grade_no TEXT NOT NULL,
  days REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS report_issue(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_no TEXT NOT NULL,
  age_no TEXT NOT NULL,
  doc_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
-- ===== conccure-15 评定名册快照（出证口径，只读分轨） =====
-- 名册正本：一次冻结一本；(track, freeze_key) 唯一是“双冻结不双册”的库级硬闸。
-- track='formal' 甲路径正式名册；track='shadow' 乙路径旁路影子名册包，升正后另立 formal 册。
CREATE TABLE IF NOT EXISTS roster_snapshot(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  snapshot_no TEXT NOT NULL UNIQUE,
  track TEXT NOT NULL,
  freeze_key TEXT NOT NULL,
  scope TEXT NOT NULL DEFAULT 'report',
  report_no TEXT,
  age_no TEXT,
  status TEXT NOT NULL,
  complete INTEGER NOT NULL DEFAULT 0,
  item_count INTEGER NOT NULL DEFAULT 0,
  content_hash TEXT NOT NULL,
  missing TEXT,
  origin_snapshot_id INTEGER,
  actor TEXT,
  note TEXT,
  created_at TEXT,
  frozen_at TEXT,
  promoted_at TEXT,
  UNIQUE(track, freeze_key)
);
-- 名册附页条目：冻结时点的整行 JSON 副本，出证只读这里，不回读活表。
CREATE TABLE IF NOT EXISTS roster_snapshot_item(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  snapshot_id INTEGER NOT NULL,
  section TEXT NOT NULL,
  row_key TEXT NOT NULL,
  source_id INTEGER,
  seq INTEGER NOT NULL DEFAULT 0,
  payload TEXT NOT NULL,
  UNIQUE(snapshot_id, section, row_key)
);
CREATE INDEX IF NOT EXISTS idx_roster_item_snap ON roster_snapshot_item(snapshot_id);
-- 签发键挂载：一份报告至多一条有效签发绑定，键全局唯一。
CREATE TABLE IF NOT EXISTS roster_issue_binding(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  report_id INTEGER NOT NULL UNIQUE,
  report_no TEXT NOT NULL,
  snapshot_id INTEGER NOT NULL,
  freeze_key TEXT NOT NULL,
  seal_key TEXT NOT NULL UNIQUE,
  actor TEXT,
  created_at TEXT
);
-- 旁路账册：冻结/升正/签发意图的追加式流水（乙路径双写的另一写口）。
CREATE TABLE IF NOT EXISTS roster_freeze_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ledger_no TEXT NOT NULL UNIQUE,
  freeze_key TEXT NOT NULL,
  track TEXT NOT NULL,
  action TEXT NOT NULL,
  result TEXT NOT NULL,
  snapshot_id INTEGER,
  detail TEXT,
  actor TEXT,
  created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_roster_ledger_key ON roster_freeze_ledger(freeze_key);
-- 名册三表只增不改不删：在数据库层把“只读名册”钉死，应用层半修也改不动快照。
CREATE TRIGGER IF NOT EXISTS trg_roster_snapshot_immutable_upd
BEFORE UPDATE ON roster_snapshot
BEGIN
  SELECT RAISE(ABORT, '名册快照只读：禁止 UPDATE roster_snapshot');
END;
CREATE TRIGGER IF NOT EXISTS trg_roster_snapshot_immutable_del
BEFORE DELETE ON roster_snapshot
BEGIN
  SELECT RAISE(ABORT, '名册快照只读：禁止 DELETE roster_snapshot');
END;
CREATE TRIGGER IF NOT EXISTS trg_roster_item_immutable_upd
BEFORE UPDATE ON roster_snapshot_item
BEGIN
  SELECT RAISE(ABORT, '名册附页只读：禁止 UPDATE roster_snapshot_item');
END;
CREATE TRIGGER IF NOT EXISTS trg_roster_item_immutable_del
BEFORE DELETE ON roster_snapshot_item
BEGIN
  SELECT RAISE(ABORT, '名册附页只读：禁止 DELETE roster_snapshot_item');
END;
CREATE TRIGGER IF NOT EXISTS trg_roster_binding_immutable_upd
BEFORE UPDATE ON roster_issue_binding
BEGIN
  SELECT RAISE(ABORT, '签发键只读：禁止 UPDATE roster_issue_binding');
END;
CREATE TRIGGER IF NOT EXISTS trg_roster_binding_immutable_del
BEFORE DELETE ON roster_issue_binding
BEGIN
  SELECT RAISE(ABORT, '签发键只读：禁止 DELETE roster_issue_binding');
END;
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
