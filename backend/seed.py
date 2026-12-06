# -*- coding: utf-8 -*-
from __future__ import annotations
from db import connect, ensure_db, now_iso
from auth import ensure_users


def seed_data() -> None:
    ensure_users()
    ensure_db()
    with connect() as conn:
        # 任取第一业务表判断是否已有种子
        first = 'cast_batch'
        n = conn.execute(f"SELECT COUNT(*) AS c FROM {first}").fetchone()["c"]
        if n:
            return
        conn.execute("INSERT INTO cast_batch(cast_no, mix, cubes, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['CAST-01', 'MIX-01', 11.0, '草稿', 'seed-casts', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO demold_mark(demold_no, cast_no, mark_code, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['DEMO-02', 'CAST-02', 'MARK-02', '试拆', 'seed-demolds', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO std_pool(pool_no, demold_no, pool_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['POOL-03', 'DEMO-03', 13.0, '待入', 'seed-pools', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO field_cure(field_no, pool_no, site_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['FIEL-04', 'POOL-04', 14.0, '未齐', 'seed-fields', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO break_test(break_no, field_no, kn, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['BREA-05', 'FIEL-05', 15.0, '未记', 'seed-breaks', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO strength_grade(grade_no, break_no, mpa, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['GRAD-06', 'BREA-06', 16.0, '未评', 'seed-grades', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO age_ledger(age_no, grade_no, days, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['AGE_-07', 'GRAD-07', 17.0, '待记', 'seed-ages', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO report_issue(report_no, age_no, doc_code, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['REPO-08', 'AGE_-08', 'DOC_-08', '草稿', 'seed-reports', 'seeder', now_iso(), now_iso()])
        conn.commit()
