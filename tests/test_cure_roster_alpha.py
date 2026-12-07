# -*- coding: utf-8 -*-
"""test_cure_roster_alpha.py — 甲路径：正式名册快照（formal track）。

钉死的口径（任务书甲路径）：
1. 出证前必须冻住一份整本名册快照；快照未落 / 内容残缺时，签章灯一律不亮；
2. 签发写口在同一事务内写入只读名册并挂签发键；缺快照则整笔回滚，签发条数不涨；
3. 已出证口径只读快照集合：活评定/龄期事后修改不进快照，两轨分轨；
4. 签发列表、名册附页、评定源页(grades)、龄期台账(ages)、联读门(cure_gate) 同缺同红；
5. 仓库自带的“残册种子”（业务键错链）不得偷出证；只挂签发键的半修不得让灯假绿；
6. 名册表在库级只读（触发器拒改删），不存在第二本正式册。

这些测试在实现前运行必须先红（services.roster_svc 尚不存在）。
"""
from __future__ import annotations

import sqlite3

import pytest

import _roster_kit as RK
from services import roster_svc
from services import reports_svc, grades_svc, ages_svc, cure_gate


# ---------------------------------------------------------------------------
# 失败测甲：签章已亮而名册快照空 —— 缺快照签发必须整笔回滚、四页同红
# ---------------------------------------------------------------------------

def test_alpha_missing_snapshot_rolls_back_issuance_and_all_surfaces_red(tmp_path):
    RK.use_db(tmp_path)
    # 只有报告锚点，其 age_no 在龄期活表中根本不存在 → 名册为空
    RK.insert_report("REPO-A1", "AGE-GHOST-1")

    before = RK.table_rows("report_issue")
    assert len(before) == 1 and before[0]["status"] == "草稿"

    # 甲路径签发：无快照、活链也拼不出整本名册 → 整笔回滚
    with pytest.raises(roster_svc.RosterError) as ei:
        reports_svc.issue_report({"report_no": "REPO-A1"}, actor="dispatcher")
    assert ei.value.code in {"ROSTER_SNAPSHOT_MISSING", "ROSTER_INCOMPLETE"}

    # 收口：签发条数不涨、状态不翻
    after = RK.table_rows("report_issue")
    assert len(after) == 1
    assert after[0]["status"] != "已签发"

    # 签章灯不亮，并明确点出缺名册快照
    st = roster_svc.seal_state(report_no="REPO-A1")
    assert st["lit"] is False
    assert st["ready"] is False
    assert st["state"] in {"missing", "incomplete"}
    assert "ROSTER" in st.get("code", "")

    # 详情点出缺名册快照
    detail = reports_svc.issuance_detail(after[0]["id"])
    assert detail["roster_missing"] is True
    assert detail["roster"] is None

    # 名册附页同缺（空册，不得用活表冒充）
    appx = roster_svc.roster_appendix(report_no="REPO-A1")
    assert appx["exists"] is False
    assert appx["complete"] is False
    assert appx["items"] == []
    assert appx["sections"] == {}

    # 假绿分属四个模块：全部必须红，不得有任何一个单点救齐
    assert grades_svc.issuance_light(report_no="REPO-A1")["light"] == "red"
    age_view = ages_svc.roster_age_view(report_no="REPO-A1")
    assert age_view["light"] == "red"
    assert age_view["ages"] == [] and age_view["roster_missing"] is True
    gate = cure_gate.roster_gate("REPO-A1")
    assert gate["all_green"] is False
    assert any(c["ok"] is False for c in gate["checks"])

    # 库内不得留下快照 / 签发键
    assert RK.count("roster_snapshot") == 0
    assert RK.count("roster_snapshot_item") == 0
    assert RK.count("roster_issue_binding") == 0


# ---------------------------------------------------------------------------
# 夹具残册偷出证：仓库 seed 的错链名册必须先复现挂红，才允许改代码
# ---------------------------------------------------------------------------

def test_alpha_residual_seed_fixture_cannot_smuggle_certificate(tmp_path):
    RK.use_db(tmp_path)
    from seed import seed_data
    seed_data()  # 八表各一行但业务键逐环错链（REPO-08→AGE_-08 缺失 …）

    reports = RK.table_rows("report_issue")
    assert len(reports) == 1
    assert reports[0]["report_no"] == "REPO-08"

    with pytest.raises(roster_svc.RosterError):
        reports_svc.issue_report({"report_no": "REPO-08"}, actor="dispatcher")

    rows = RK.table_rows("report_issue")
    assert len(rows) == 1
    assert rows[0]["status"] == "草稿"  # 残册不得把签发写口顶成已签发

    st = roster_svc.seal_state(report_no="REPO-08")
    assert st["lit"] is False and st["ready"] is False
    assert grades_svc.issuance_light(report_no="REPO-08")["light"] == "red"
    assert cure_gate.roster_gate("REPO-08")["all_green"] is False


def test_alpha_key_only_half_fix_dangling_binding_still_red(tmp_path):
    """半修只挂签发键（手工插一条指向空/残快照的 binding）时，灯与门仍须红。"""
    RK.use_db(tmp_path)
    keys = RK.insert_partial_roster(prefix="HK")
    rid = RK.scalar("SELECT id FROM report_issue WHERE report_no=?", (keys["report_no"],))

    # 模拟“只挂签发键”的半修：直接造一条指向不存在快照的签发键
    with RK.connect() as c:
        c.execute(
            "INSERT INTO roster_issue_binding(report_id, report_no, snapshot_id, freeze_key,"
            " seal_key, actor, created_at) VALUES (?,?,?,?,?,?,?)",
            (rid, keys["report_no"], 999999, f"report:{keys['report_no']}",
             "SEAL-FAKE-KEY-0001", "half-fix", RK.now_iso()),
        )
        c.commit()
        # 甚至把报告状态硬翻成已签发
        c.execute("UPDATE report_issue SET status='已签发' WHERE id=?", (rid,))
        c.commit()

    st = roster_svc.seal_state(report_no=keys["report_no"])
    assert st["lit"] is False  # 键在、快照空 → 不得亮签章
    assert grades_svc.issuance_light(report_no=keys["report_no"])["light"] == "red"
    board = reports_svc.roster_board()
    row = next(r for r in board["items"] if r["report_no"] == keys["report_no"])
    assert row["seal_lit"] is False
    assert cure_gate.roster_gate(keys["report_no"])["all_green"] is False


# ---------------------------------------------------------------------------
# 正路：冻结整本名册 → 活表继续改不进快照 → 同事务签发挂键 → 读口径分轨
# ---------------------------------------------------------------------------

def test_alpha_freeze_live_mutation_isolation_issue_binds_key(tmp_path):
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("AL")

    # 1) 点“冻结名册”：整本七段一册，齐套才亮就绪
    snap = roster_svc.freeze_roster(
        {"report_no": keys["report_no"], "note": "alpha 冻结"}, actor="dispatcher"
    )
    assert snap["track"] == "formal"
    assert snap["complete"] == 1
    assert snap["item_count"] == 7
    assert snap["content_hash"] and len(snap["content_hash"]) == 64
    assert set(snap["sections"].keys()) == {
        "casts", "demolds", "pools", "fields", "breaks", "grades", "ages"
    }
    assert snap["sections"]["grades"][0]["mpa"] == 30.5
    assert snap["sections"]["ages"][0]["days"] == 28.0

    st = roster_svc.seal_state(report_no=keys["report_no"])
    assert st["ready"] is True and st["lit"] is False  # 快照落了，签章尚未盖

    # 2) 冻结后强度评定活表继续改、龄期活表继续改、还新增活行 —— 都不得进快照
    with RK.connect() as c:
        c.execute("UPDATE strength_grade SET mpa=?, status=?, updated_at=? WHERE grade_no=?",
                  (99.9, "已封", RK.now_iso(), keys["grade_no"]))
        c.execute("UPDATE age_ledger SET days=?, updated_at=? WHERE age_no=?",
                  (99.0, RK.now_iso(), keys["age_no"]))
        ts = RK.now_iso()
        c.execute(
            "INSERT INTO strength_grade(grade_no, break_no, mpa, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("GRADE-AL-LIVE-NEW", keys["break_no"], 88.8, "正式", "冻结后新增活评定",
             "live", ts, ts),
        )
        c.execute(
            "INSERT INTO age_ledger(age_no, grade_no, days, status, note, actor, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            ("AGE-AL-LIVE-NEW", "GRADE-AL-LIVE-NEW", 3.0, "待记", "冻结后新增活龄期",
             "live", ts, ts),
        )
        c.commit()

    # 快照仍是冻结时点口径
    appx = roster_svc.roster_appendix(report_no=keys["report_no"])
    assert appx["complete"] is True
    assert appx["sections"]["grades"][0]["mpa"] == 30.5
    assert appx["sections"]["ages"][0]["days"] == 28.0
    grade_keys = {r["row_key"] for r in appx["items"] if r["section"] == "grades"}
    age_keys = {r["row_key"] for r in appx["items"] if r["section"] == "ages"}
    assert "GRADE-AL-LIVE-NEW" not in grade_keys
    assert "AGE-AL-LIVE-NEW" not in age_keys
    assert roster_svc.verify_snapshot(appx["snapshot_id"])["ok"] is True

    # 3) 正式签发：挂签发键、翻状态，同一签发口径读快照集合
    issued = reports_svc.issue_report({"report_no": keys["report_no"]}, actor="dispatcher")
    assert issued["report"]["status"] == "已签发"
    assert issued["binding"]["seal_key"].startswith("SEAL-")
    assert issued["binding"]["snapshot_id"] == appx["snapshot_id"]

    st2 = roster_svc.seal_state(report_no=keys["report_no"])
    assert st2["lit"] is True and st2["state"] == "issued"
    assert grades_svc.issuance_light(report_no=keys["report_no"])["light"] == "green"
    age_view = ages_svc.roster_age_view(report_no=keys["report_no"])
    assert age_view["light"] == "green"
    assert age_view["ages"][0]["days"] == 28.0  # 名册读，不读活表 99
    assert cure_gate.roster_gate(keys["report_no"])["all_green"] is True

    detail = reports_svc.issuance_detail(keys["report_id"])
    assert detail["roster_missing"] is False
    assert detail["roster"]["snapshot_id"] == appx["snapshot_id"]
    assert detail["binding"]["seal_key"] == issued["binding"]["seal_key"]

    # 签发条数：报告仍只有一条（状态翻转，不新增签发记录条数）
    assert RK.count("report_issue") == 1
    assert RK.count("roster_issue_binding") == 1


def test_alpha_issue_without_prefreeze_writes_roster_and_key_in_one_txn(tmp_path):
    """签发写口自身在同一事务里写入整本名册并挂签发键（无需先点冻结）。"""
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("TX")
    assert RK.count("roster_snapshot") == 0

    out = reports_svc.issue_report({"report_no": keys["report_no"]}, actor="dispatcher")

    assert out["report"]["status"] == "已签发"
    assert RK.count("roster_snapshot", "track='formal'") == 1
    snap = roster_svc.get_snapshot(out["binding"]["snapshot_id"])
    assert snap["complete"] == 1 and snap["item_count"] == 7
    assert RK.count("roster_issue_binding") == 1
    # 事务原子性的旁证：绑定键与名册、报告三者指向一致
    row = RK.table_rows("roster_issue_binding")[0]
    assert row["report_no"] == keys["report_no"]
    assert row["snapshot_id"] == snap["id"]
    assert RK.scalar("SELECT status FROM report_issue WHERE id=?", (keys["report_id"],)) == "已签发"


def test_alpha_snapshot_tables_are_readonly_at_database_level(tmp_path):
    RK.use_db(tmp_path)
    keys = RK.insert_full_chain("RO")
    snap = roster_svc.freeze_roster({"report_no": keys["report_no"]}, actor="dispatcher")
    sid = snap["snapshot_id"] if "snapshot_id" in snap else snap["id"]

    # 触发器 RAISE(ABORT) 在不同 sqlite3 版本可能映射为 IntegrityError/OperationalError，
    # 共同基类 sqlite3.DatabaseError；两种映射都证明库级只读生效。
    with pytest.raises(sqlite3.DatabaseError):
        with RK.connect() as c:
            c.execute("UPDATE roster_snapshot SET complete=0 WHERE id=?", (sid,))
            c.commit()
    with pytest.raises(sqlite3.DatabaseError):
        with RK.connect() as c:
            c.execute("DELETE FROM roster_snapshot_item WHERE snapshot_id=?", (sid,))
            c.commit()


def test_alpha_generic_create_cannot_smuggle_issued_status(tmp_path):
    """通用写入口 POST /api/reports 不得直接落 status=已签发 绕开名册签发写口。

    正式出证只有一条路：reports_svc.issue_report → 同事务名册快照 + 签发键。
    裸插一条“已签发”报告属于走私；即便灯裁判不会认它，写口本身也必须拒绝。
    """
    RK.use_db(tmp_path)
    with pytest.raises(ValueError) as ei:
        reports_svc.create_item(
            {"report_no": "REPO-SMUG", "age_no": "AGE-SMUG", "doc_code": "DOC-SMUG",
             "status": "已签发", "note": "试图直接写已签发"},
            actor="dispatcher",
        )
    assert "签发" in str(ei.value)
    assert RK.count("report_issue") == 0
    assert RK.count("roster_snapshot") == 0
    assert RK.count("roster_issue_binding") == 0


def test_alpha_roster_board_lists_three_surfaces_consistent(tmp_path):
    RK.use_db(tmp_path)
    k1 = RK.insert_full_chain("B1")
    RK.insert_report("REPO-B2", "AGE-NOPE-B2")

    board = reports_svc.roster_board()
    assert board["total"] == 2
    assert board["issued_count"] == 0
    by_no = {r["report_no"]: r for r in board["items"]}
    assert by_no[k1["report_no"]]["roster_state"] == "missing"
    assert by_no["REPO-B2"]["roster_state"] == "missing"
    assert all(r["seal_lit"] is False for r in board["items"])

    # 冻结 B1 后，签发列表与附页、评定源页口径同时转为齐套
    roster_svc.freeze_roster({"report_no": k1["report_no"]}, actor="dispatcher")
    board2 = reports_svc.roster_board()
    by_no2 = {r["report_no"]: r for r in board2["items"]}
    assert by_no2[k1["report_no"]]["roster_state"] == "frozen"
    assert by_no2[k1["report_no"]]["seal_lit"] is False
    assert by_no2["REPO-B2"]["roster_state"] == "missing"
    assert grades_svc.issuance_light(report_no=k1["report_no"])["light"] == "green"
    assert grades_svc.issuance_light(report_no="REPO-B2")["light"] == "red"
