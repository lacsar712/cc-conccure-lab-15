# -*- coding: utf-8 -*-
"""test_cure_roster_race.py — 名册冻结并发双请求：双冻结不得双册。

钉死的口径（争用失败测）：
1. 同一 freeze_key / 同一报告作用域，两个（乃至多个）并发冻结请求，
   数据库里只能有一本正式名册（UNIQUE(track, freeze_key) + 事务串行 + 幂等回读）；
2. 所有并发调用拿到同一个 snapshot_id / snapshot_no，整本名册条目数一致；
3. 经 HTTP 处理口（http_core.handle + 会话令牌）并发双请求同样不双册；
4. 并发签发同一报告只允许一条签发键绑定（seal_key 唯一、report 绑定唯一）；
5. 旁路账册可保留两次冻结意图（账），名册包只有一本（实）——账实可对账。

实现前运行本文件必须先红。
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

import _roster_kit as RK
from services import roster_svc
from services import reports_svc


def _freeze_concurrently(fn, n: int, **kwargs):
    """用栅栏尽量让 n 个线程同时进入冻结写口。"""
    barrier = threading.Barrier(n)
    errors: list[BaseException] = []
    results: list[dict] = []

    def worker():
        barrier.wait()
        try:
            results.append(fn(**kwargs))
        except BaseException as e:  # noqa: BLE001 — 收集后在主线程断言
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results, errors


def test_race_concurrent_formal_freezes_produce_exactly_one_roster(tmp_path):
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("RC")
    payload = {
        "freeze_key": "RACE-KEY-FORMAL-01",
        "report_no": keys["report_no"],
        "age_no": keys["age_no"],
        "note": "并发双冻结",
    }

    results, errors = _freeze_concurrently(
        roster_svc.freeze_roster, 2, payload=payload, actor="racer"
    )
    assert errors == [], errors
    assert len(results) == 2

    ids = {r["snapshot_id"] for r in results}
    nos = {r["snapshot_no"] for r in results}
    assert len(ids) == 1, f"双冻结双册: {ids}"
    assert len(nos) == 1

    # 库里同一 (track, freeze_key) 只有一本正式册
    rows = RK.table_rows("roster_snapshot")
    formal = [r for r in rows if r["track"] == "formal"
              and r["freeze_key"] == "RACE-KEY-FORMAL-01"]
    assert len(formal) == 1, f"名册表出现 {len(formal)} 本: {[r['id'] for r in formal]}"
    assert formal[0]["complete"] == 1
    assert RK.count("roster_snapshot_item",
                    "snapshot_id=?", (formal[0]["id"],)) == 7

    # 两次冻结意图都进旁路账册（账可两条），但包只有一本（实只有一册）
    ledgers = [l for l in RK.table_rows("roster_freeze_ledger")
               if l["freeze_key"] == "RACE-KEY-FORMAL-01"]
    assert len(ledgers) >= 2 or len(ledgers) == 1  # 幂等命中可只补账/不补账由实现定
    assert RK.count("roster_snapshot") == 1


def test_race_four_concurrent_freezes_still_one_book(tmp_path):
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("R4")
    payload = {"freeze_key": "RACE-KEY-FORMAL-04", "report_no": keys["report_no"]}

    results, errors = _freeze_concurrently(
        roster_svc.freeze_roster, 4, payload=payload, actor="racer"
    )
    assert errors == [], errors
    assert {r["snapshot_id"] for r in results} == {
        RK.scalar("SELECT id FROM roster_snapshot WHERE freeze_key=?", ("RACE-KEY-FORMAL-04",))
    }
    assert RK.count("roster_snapshot",
                    "track='formal' AND freeze_key=?", ("RACE-KEY-FORMAL-04",)) == 1


def test_race_http_dual_freeze_requests_no_dual_roster(tmp_path):
    RK.use_db(tmp_path)
    from auth import login
    from http_core import handle
    keys = RK.insert_full_chain("RH")
    token = login("dispatcher", "conccure")
    assert token

    body = {
        "freeze_key": "RACE-HTTP-01",
        "report_no": keys["report_no"],
        "track": "formal",
    }
    headers = {"X-Conccure-Token": token, "Content-Type": "application/json"}
    outcomes: list[tuple[int, dict]] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker():
        barrier.wait()
        try:
            st, b, ct, set_c, del_c, redir = handle(
                "POST", "/api/roster/freeze", dict(body), {}, headers
            )
            import json
            outcomes.append((st, json.loads(b.decode("utf-8"))))
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert errors == [], errors
    assert len(outcomes) == 2
    for st, data in outcomes:
        assert st == 200, (st, data)
    snap_ids = {d.get("snapshot", {}).get("snapshot_id") or d.get("snapshot_id")
                for _, d in outcomes}
    assert len(snap_ids) == 1, outcomes

    assert RK.count("roster_snapshot",
                    "track='formal' AND freeze_key=?", ("RACE-HTTP-01",)) == 1
    # 经 HTTP 读灯也必须是齐套/未盖印状态
    st, b, *_ = handle("GET",
                      "/api/roster/seal-state?report_no=" + keys["report_no"],
                      {}, {}, headers)
    import json
    light = json.loads(b.decode("utf-8"))
    assert st == 200 and light["lit"] is False and light["ready"] is True


def test_race_concurrent_issue_binds_single_seal_key(tmp_path):
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("RI")
    roster_svc.freeze_roster({"report_no": keys["report_no"]}, actor="dispatcher")

    payload = {"report_no": keys["report_no"]}
    outcomes, errors = _freeze_concurrently(
        reports_svc.issue_report, 2, payload=payload, actor="dispatcher"
    )
    assert errors == [], errors
    assert len(outcomes) == 2

    assert RK.count("roster_issue_binding") == 1
    seal_keys = {r["seal_key"] for r in RK.table_rows("roster_issue_binding")}
    assert len(seal_keys) == 1
    assert RK.scalar("SELECT status FROM report_issue WHERE id=?",
                     (keys["report_id"],)) == "已签发"
    # 两次签发调用返回同一签发键（幂等），签发条数不涨
    assert {o["binding"]["seal_key"] for o in outcomes} == seal_keys
    assert RK.count("report_issue") == 1
