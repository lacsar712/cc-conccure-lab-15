# -*- coding: utf-8 -*-
"""名册快照三测共用夹具（alpha / beta / race）。

只提供：
- 后端/测试目录 sys.path 装载；
- 每个用例独立的临时 SQLite（直接改写 db 模块全局路径，保证同一 pytest 进程内隔离）；
- 全链对齐的“整本名册”夹具与残册/单表夹具；
- 计数/连接小工具。
"""
from __future__ import annotations

import hashlib
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TESTS_DIR = ROOT / "tests"
for _p in (str(BACKEND), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import db  # noqa: E402
from db import connect, ensure_db, now_iso  # noqa: E402

# 全新库首次建表在本机文件系统上每条 DDL 都触发 fsync（~4s/用例）。
# 改为进程内只构建一次“空 schema 模板”，每个用例复制一份独立副本：
# 隔离性与全新建库等价（无任何业务数据），耗时降到毫秒级。
_TEMPLATE = Path(tempfile.gettempdir()) / "cc_conccure_roster_template.sqlite3"
_TEMPLATE_SHA = Path(tempfile.gettempdir()) / "cc_conccure_roster_template.sha256"


def _ensure_template() -> Path:
    schema_sha = hashlib.sha256(db.SCHEMA.encode("utf-8")).hexdigest()
    if _TEMPLATE.is_file() and _TEMPLATE_SHA.is_file() and _TEMPLATE_SHA.read_text().strip() == schema_sha:
        return _TEMPLATE
    if _TEMPLATE.is_file():
        _TEMPLATE.unlink()
    c = sqlite3.connect(_TEMPLATE)
    try:
        c.executescript(db.SCHEMA)
        c.execute(
            "INSERT INTO users(username, password, role) VALUES (?,?,?)",
            ("dispatcher", "conccure", "dispatcher"),
        )
        c.execute(
            "INSERT INTO users(username, password, role) VALUES (?,?,?)",
            ("observer", "conccure", "observer"),
        )
        c.commit()
    finally:
        c.close()
    _TEMPLATE_SHA.write_text(schema_sha)
    return _TEMPLATE


def use_db(tmp_path) -> Path:
    """把 db 模块指向 tmp_path 下的新库（复制空模板）并确保 schema 最新。

    返回 sqlite 文件路径。每个用例拿到的是互不相同的全新副本。
    """
    data = Path(tmp_path)
    data.mkdir(parents=True, exist_ok=True)
    db.DB_PATH = data / "conccure.sqlite3"
    db.DATA = data
    shutil.copyfile(_ensure_template(), db.DB_PATH)
    ensure_db()  # 模板之后若 SCHEMA 新增对象，IF NOT EXISTS 在此补齐
    return db.DB_PATH


def conn() -> sqlite3.Connection:
    return connect()


def count(table: str, where: str = "1=1", args=()) -> int:
    with connect() as c:
        row = c.execute(f"SELECT COUNT(*) AS n FROM {table} WHERE {where}", tuple(args)).fetchone()
    return int(row["n"])


def scalar(sql: str, args=()):
    with connect() as c:
        return c.execute(sql, tuple(args)).fetchone()[0]


def insert_report(report_no: str, age_no: str, status: str = "草稿",
                  doc_code: str | None = None, actor: str = "kit") -> dict:
    ts = now_iso()
    with connect() as c:
        cur = c.execute(
            "INSERT INTO report_issue(report_no, age_no, doc_code, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (report_no, age_no, doc_code or f"DOC-{report_no}", status, "kit-report", actor, ts, ts),
        )
        rid = int(cur.lastrowid)
        c.commit()
    return {"id": rid, "report_no": report_no, "age_no": age_no}


def insert_full_chain(prefix: str = "A", *, report_status: str = "草稿",
                      grade_mpa: float = 30.5, age_days: float = 28.0,
                      actor: str = "kit") -> dict:
    """插入一条七段全对齐、外加报告锚点的完整主链。

    键名全部带 prefix，便于同一库内构造多条链。
    返回各业务键与行 id。
    """
    keys = {
        "cast_no": f"CAST-{prefix}-1",
        "demold_no": f"DEMO-{prefix}-1",
        "pool_no": f"POOL-{prefix}-1",
        "field_no": f"FIELD-{prefix}-1",
        "break_no": f"BREAK-{prefix}-1",
        "grade_no": f"GRADE-{prefix}-1",
        "age_no": f"AGE-{prefix}-1",
        "report_no": f"REPO-{prefix}-1",
        "doc_code": f"DOC-{prefix}-1",
    }
    ts = now_iso()
    with connect() as c:
        def ins(table: str, cols: list[str], vals: list):
            ph = ", ".join("?" for _ in cols)
            cur = c.execute(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({ph})", vals
            )
            return int(cur.lastrowid)

        keys["cast_id"] = ins(
            "cast_batch",
            ["cast_no", "mix", "cubes", "status", "note", "actor", "created_at", "updated_at"],
            [keys["cast_no"], f"MIX-{prefix}", 12.0, "已完成", "kit-cast", actor, ts, ts],
        )
        keys["demold_id"] = ins(
            "demold_mark",
            ["demold_no", "cast_no", "mark_code", "status", "note", "actor", "created_at", "updated_at"],
            [keys["demold_no"], keys["cast_no"], f"MARK-{prefix}", "已完成", "kit-demold", actor, ts, ts],
        )
        keys["pool_id"] = ins(
            "std_pool",
            ["pool_no", "demold_no", "pool_c", "status", "note", "actor", "created_at", "updated_at"],
            [keys["pool_no"], keys["demold_no"], 20.0, "已完成", "kit-pool", actor, ts, ts],
        )
        keys["field_id"] = ins(
            "field_cure",
            ["field_no", "pool_no", "site_c", "status", "note", "actor", "created_at", "updated_at"],
            [keys["field_no"], keys["pool_no"], 21.0, "已完成", "kit-field", actor, ts, ts],
        )
        keys["break_id"] = ins(
            "break_test",
            ["break_no", "field_no", "kn", "status", "note", "actor", "created_at", "updated_at"],
            [keys["break_no"], keys["field_no"], 520.0, "已完成", "kit-break", actor, ts, ts],
        )
        keys["grade_id"] = ins(
            "strength_grade",
            ["grade_no", "break_no", "mpa", "status", "note", "actor", "created_at", "updated_at"],
            [keys["grade_no"], keys["break_no"], grade_mpa, "正式", "kit-grade-frozen-baseline", actor, ts, ts],
        )
        keys["age_id"] = ins(
            "age_ledger",
            ["age_no", "grade_no", "days", "status", "note", "actor", "created_at", "updated_at"],
            [keys["age_no"], keys["grade_no"], age_days, "正式", "kit-age-frozen-baseline", actor, ts, ts],
        )
        keys["report_id"] = ins(
            "report_issue",
            ["report_no", "age_no", "doc_code", "status", "note", "actor", "created_at", "updated_at"],
            [keys["report_no"], keys["age_no"], keys["doc_code"], report_status, "kit-report", actor, ts, ts],
        )
        c.commit()
    return keys


def insert_partial_roster(prefix: str = "P", *, actor: str = "kit") -> dict:
    """残册：报告→龄期→强度评定能挂上，但 grade 指向不存在的 break，上游全断。"""
    ts = now_iso()
    keys = {
        "age_no": f"AGE-{prefix}-1",
        "grade_no": f"GRADE-{prefix}-1",
        "report_no": f"REPO-{prefix}-1",
        "broken_break_no": f"BREAK-{prefix}-MISSING",
    }
    with connect() as c:
        c.execute(
            "INSERT INTO strength_grade(grade_no, break_no, mpa, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            [keys["grade_no"], keys["broken_break_no"], 21.0, "未评", "kit-broken-grade", actor, ts, ts],
        )
        c.execute(
            "INSERT INTO age_ledger(age_no, grade_no, days, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            [keys["age_no"], keys["grade_no"], 7.0, "待记", "kit-broken-age", actor, ts, ts],
        )
        c.execute(
            "INSERT INTO report_issue(report_no, age_no, doc_code, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            [keys["report_no"], keys["age_no"], f"DOC-{prefix}", "草稿", "kit-broken-report", actor, ts, ts],
        )
        c.commit()
    return keys


def table_rows(table: str) -> list[dict]:
    with connect() as c:
        rows = c.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
    return [dict(r) for r in rows]
