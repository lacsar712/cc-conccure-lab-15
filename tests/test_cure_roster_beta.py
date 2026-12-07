# -*- coding: utf-8 -*-
"""test_cure_roster_beta.py — 乙路径：旁路账册 + 影子名册包（shadow track）。

钉死的口径（任务书乙路径）：
1. 冻结意图先进旁路账册 roster_freeze_ledger，并双写两轨中的影子名册包
   （roster_snapshot.track='shadow' + roster_snapshot_item）；
2. 乙路径全程正式 reports 表零改（条数/状态/更新时间不动），不挂正式签发键；
3. 失败测乙：grades 出证灯不得把残缺影子名册当齐套假绿；reports/cure_gate/ages
   四个读口同判红；只挂签发键的半修同样不得点亮；
4. 禁止局部刷新冒充整本名册：残链包 complete=0 且 missing 逐环点名，
   只有七段全链齐套的影子包才允许升正；
5. 升正（promote）后出证改读正式名册快照集合，冻结后的活评定/龄期改动不进包。

实现前运行本文件必须先红。
"""
from __future__ import annotations

import pytest

import _roster_kit as RK
from services import roster_svc
from services import reports_svc, grades_svc, ages_svc, cure_gate


def test_beta_shadow_freeze_writes_ledger_and_package_but_reports_untouched(tmp_path):
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("BT")

    reports_before = RK.table_rows("report_issue")
    assert len(reports_before) == 1
    before_sig = [(r["id"], r["status"], r["updated_at"]) for r in reports_before]

    snap = roster_svc.freeze_roster(
        {"report_no": keys["report_no"], "track": "shadow", "note": "乙路径冻结意图"},
        actor="dispatcher",
    )

    # 影子名册包落库且为整本齐套
    assert snap["track"] == "shadow"
    assert snap["complete"] == 1
    assert snap["item_count"] == 7
    assert RK.count("roster_snapshot", "track='shadow'") == 1
    assert RK.count("roster_snapshot_item") == 7

    # 旁路账册记下冻结意图（双写的另一写口）
    ledgers = RK.table_rows("roster_freeze_ledger")
    assert len(ledgers) >= 1
    assert any(l["action"] == "freeze" and l["snapshot_id"] == snap["snapshot_id"]
               and l["track"] == "shadow" for l in ledgers)

    # 正式 reports 零改：条数、状态、updated_at 全不变；正式签发键一条没有
    reports_after = RK.table_rows("report_issue")
    assert [(r["id"], r["status"], r["updated_at"]) for r in reports_after] == before_sig
    assert RK.count("roster_issue_binding") == 0
    assert RK.count("roster_snapshot", "track='formal'") == 0

    # 影子轨不得点亮正式签章/出证灯
    st = roster_svc.seal_state(report_no=keys["report_no"])
    assert st["lit"] is False
    assert st["ready"] is False  # 正式轨尚无齐套名册
    assert grades_svc.issuance_light(report_no=keys["report_no"])["light"] == "red"


def test_beta_incomplete_shadow_roster_is_not_fake_green_across_four_modules(tmp_path):
    """失败测乙：残缺名册（age→grade 可挂、grade→break 断链）被当齐套假绿。"""
    RK.use_db(tmp_path)
    keys = RK.insert_partial_roster(prefix="BR")
    rid = RK.scalar("SELECT id FROM report_issue WHERE report_no=?", (keys["report_no"],))

    # 乙路径冻结残册：影子包允许落账留痕，但必须自报残缺
    snap = roster_svc.freeze_roster(
        {"report_no": keys["report_no"], "track": "shadow"}, actor="dispatcher"
    )
    assert snap["track"] == "shadow"
    assert snap["complete"] == 0
    assert snap["item_count"] < 7
    missing_stages = {m.get("stage") or m.get("section") for m in snap["missing"]}
    assert "break_test" in missing_stages or any("break" in str(m) for m in snap["missing"])

    # 旁路账册结果必须是 incomplete，不得记成 complete
    led = RK.table_rows("roster_freeze_ledger")[-1]
    assert led["result"] in {"incomplete", "partial"}

    # 四个模块的出证/齐套读口全部判红 —— 这是本题的核心防假绿面
    g = grades_svc.issuance_light(report_no=keys["report_no"])
    assert g["light"] == "red", g
    assert g["code"] in {"ROSTER_INCOMPLETE", "ROSTER_SNAPSHOT_MISSING"}

    board = reports_svc.roster_board()
    row = next(r for r in board["items"] if r["report_no"] == keys["report_no"])
    assert row["seal_lit"] is False
    assert row["roster_state"] in {"incomplete", "missing"}

    gate = cure_gate.roster_gate(keys["report_no"])
    assert gate["all_green"] is False
    assert not all(c["ok"] for c in gate["checks"])

    age_view = ages_svc.roster_age_view(report_no=keys["report_no"])
    assert age_view["light"] == "red"
    assert age_view["roster_missing"] is True
    assert age_view["ages"] == []  # 正式名册集合为空，绝不回退读活表凑数

    # 半修变体：只往残影子包上挂一条签发键（不补名册内容），假绿仍须红
    with RK.connect() as c:
        c.execute(
            "INSERT INTO roster_issue_binding(report_id, report_no, snapshot_id, freeze_key,"
            " seal_key, actor, created_at) VALUES (?,?,?,?,?,?,?)",
            (rid, keys["report_no"], snap["snapshot_id"],
             f"report:{keys['report_no']}", "SEAL-BETA-HALF-0001", "half-fix", RK.now_iso()),
        )
        c.commit()
    assert grades_svc.issuance_light(report_no=keys["report_no"])["light"] == "red"
    assert roster_svc.seal_state(report_no=keys["report_no"])["lit"] is False
    assert cure_gate.roster_gate(keys["report_no"])["all_green"] is False


def test_beta_partial_refresh_cannot_produce_complete_book(tmp_path):
    """局部刷新/单表写入不能冒充整本名册：缺环即 complete=0，正式冻结直接回滚。"""
    RK.use_db(tmp_path)
    keys = RK.insert_partial_roster(prefix="BP")

    # 乙影子：残缺包永不为齐套
    shadow = roster_svc.freeze_roster(
        {"report_no": keys["report_no"], "track": "shadow"}, actor="dispatcher"
    )
    assert shadow["complete"] == 0

    # 甲正式轨遇到残册：整笔回滚，连账册/快照都不留
    with pytest.raises(roster_svc.RosterError):
        roster_svc.freeze_roster({"report_no": keys["report_no"]}, actor="dispatcher")
    assert RK.count("roster_snapshot", "track='formal'") == 0
    assert RK.count("roster_freeze_ledger", "track='formal'") == 0

    # 残缺影子包不允许升正
    with pytest.raises(roster_svc.RosterError):
        roster_svc.promote_shadow(snapshot_id=shadow["snapshot_id"], actor="dispatcher")
    assert RK.count("roster_snapshot", "track='formal'") == 0


def test_beta_promote_complete_shadow_then_issue_reads_snapshot_set(tmp_path):
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("BM", grade_mpa=42.0, age_days=28.0)

    shadow = roster_svc.freeze_roster(
        {"report_no": keys["report_no"], "track": "shadow"}, actor="dispatcher"
    )
    assert shadow["complete"] == 1
    old_hash = shadow["content_hash"]

    # 冻结后、升正前，活评定与活龄期被改写并新增活行
    with RK.connect() as c:
        c.execute("UPDATE strength_grade SET mpa=? WHERE grade_no=?", (77.7, keys["grade_no"]))
        c.execute("UPDATE age_ledger SET days=? WHERE age_no=?", (60.0, keys["age_no"]))
        ts = RK.now_iso()
        c.execute(
            "INSERT INTO strength_grade(grade_no, break_no, mpa, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("GRADE-BM-LIVE", keys["break_no"], 1.0, "未评", "升正前活改", "live", ts, ts),
        )
        c.commit()

    # 升正：影子包复制为正式名册集合（哈希/条数一致），并记旁路升正账
    formal = roster_svc.promote_shadow(snapshot_id=shadow["snapshot_id"], actor="dispatcher")
    assert formal["track"] == "formal"
    assert formal["complete"] == 1
    assert formal["content_hash"] == old_hash
    assert formal["item_count"] == 7
    assert RK.count("roster_freeze_ledger", "action='promote'") >= 1

    # 升正后 reports 仍未被乙路径改动，直到显式签发
    assert RK.table_rows("report_issue")[0]["status"] == "草稿"
    assert grades_svc.issuance_light(report_no=keys["report_no"])["light"] == "green"

    # 出证：改读名册快照集合 —— 冻结值 42.0 / 28 天，活表 77.7 / 60 与新增行均不进包
    issued = reports_svc.issue_report({"report_no": keys["report_no"]}, actor="dispatcher")
    assert issued["report"]["status"] == "已签发"
    g_rows = grades_svc.roster_grade_rows(report_no=keys["report_no"])
    assert len(g_rows) == 1
    assert g_rows[0]["mpa"] == 42.0
    age_view = ages_svc.roster_age_view(report_no=keys["report_no"])
    assert age_view["ages"][0]["days"] == 28.0
    assert all(r["grade_no"] != "GRADE-BM-LIVE" for r in g_rows)

    # 账实对账：快照哈希自洽、账册↔包↔键联查无断链
    recon = roster_svc.reconcile()
    assert recon["integrity_ok"] is True
    assert any(d["section"] == "grades" and d["frozen_mpa"] == 42.0
               and d["live_mpa"] == 77.7 and d["drifted"] is True
               for d in recon.get("live_drift", []))
