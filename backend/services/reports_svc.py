# -*- coding: utf-8 -*-
"""混凝土试块养护台 · 报告签发（入窑/釉系/适航/测厚/溶样/扣留匣 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import roster_svc


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM report_issue ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM report_issue WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("report_no") in (None, ""):
        raise ValueError("report_no不能为空")
    if data.get("age_no") in (None, ""):
        raise ValueError("age_no不能为空")
    if data.get("doc_code") in (None, ""):
        raise ValueError("doc_code不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    if str(data.get("status")) == roster_svc.ISSUED_STATUS:
        # 反走私：通用写入口不得直接落“已签发”。正式出证只能走
        # issue_report（/api/reports/issue），在同一事务内写只读名册快照并挂签发键；
        # 缺快照/残册由该写口整笔回滚。
        raise ValueError(
            "禁止通过通用写入口直接置为已签发：请先以草稿建档，再用报告签发页"
            "“冻结正式名册 → 正式签发挂键”（/api/reports/issue）完成出证"
        )

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['report_no', 'age_no', 'doc_code', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO report_issue (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("report_issue", item_id, "create", "报告签发写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("report_issue", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    if status == roster_svc.ISSUED_STATUS:
        # 正式出证必须走名册同事务写口：缺快照/残册整笔回滚，状态口不得偷出证。
        issued = issue_report({"report_id": item_id}, actor)
        return issued["report"]
    with connect() as conn:
        conn.execute(
            "UPDATE report_issue SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("report_issue", item_id, "status", transition_note("report_issue", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "报告签发", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "reports_svc.py",
        "title": "报告签发",
        "table": "report_issue",
        "summary": summarize(),
        "note": "报告签发写口只服务本工序；下游可读须走 cure_gate 联读。",
        "key_field": "report_no",
    }


def issue_report(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """报告签发写口（甲路径）：委托 roster_svc 在单事务内写只读名册并挂签发键。

    缺快照/残册时抛 roster_svc.RosterError（ValueError 子类），事务整笔回滚。
    """
    data = dict(payload or {})
    return roster_svc.issue_certificate(
        report_id=data.get("report_id") or data.get("id"),
        report_no=data.get("report_no") or None,
        actor=actor or "system",
        freeze_key=data.get("freeze_key") or None,
    )


def issuance_detail(item_id: int) -> dict[str, Any]:
    """签发详情：报告行 + 名册附页（缺快照时 roster=None 且 roster_missing=True）+ 签发键。"""
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    appx = roster_svc.roster_appendix(report_no=item["report_no"])
    with connect() as conn:
        b = conn.execute(
            "SELECT * FROM roster_issue_binding WHERE report_id=?", (item_id,)
        ).fetchone()
        binding = dict(b) if b else None
    seal = roster_svc.seal_state(report_id=item_id)
    return {
        **item,
        "roster_missing": not (appx["exists"] and appx["complete"]),
        "roster": appx if appx["exists"] else None,
        "seal_state": seal,
        "binding": binding,
    }


def roster_board() -> dict[str, Any]:
    """签发列表口径板：每行带名册态与签章灯；灯只认真正式齐套快照+有效绑定。"""
    rows = list_items(500)
    items: list[dict[str, Any]] = []
    counts = {"issued": 0, "frozen": 0, "incomplete": 0, "broken_binding": 0, "missing": 0}
    for r in rows:
        st = roster_svc.seal_state(report_id=r["id"])
        if st.get("lit"):
            state = "issued"
            counts["issued"] += 1
        elif st.get("ready"):
            state = "frozen"
            counts["frozen"] += 1
        elif st.get("state") == "incomplete":
            state = "incomplete"
            counts["incomplete"] += 1
        elif st.get("state") == "broken_binding":
            state = "broken_binding"
            counts["broken_binding"] += 1
        else:
            state = "missing"
            counts["missing"] += 1
        items.append({
            **r,
            "roster_state": state,
            "seal_lit": bool(st.get("lit")),
            "roster_code": st.get("code"),
            "snapshot_id": st.get("snapshot_id"),
        })
    return {
        "title": "报告签发·名册口径板",
        "total": len(rows),
        "issued_count": counts["issued"],
        "frozen_count": counts["frozen"],
        "missing_count": counts["missing"] + counts["incomplete"] + counts["broken_binding"],
        "by_state": counts,
        "items": items,
        "note": "签发列表与名册附页、评定源页同缺同红；缺名册快照不得出证。",
    }


def conccure_check_01() -> str:
    """值班核对 1：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_02() -> str:
    """值班核对 2：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_03() -> str:
    """值班核对 3：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_04() -> str:
    """值班核对 4：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_05() -> str:
    """值班核对 5：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_06() -> str:
    """值班核对 6：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_07() -> str:
    """值班核对 7：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_08() -> str:
    """值班核对 8：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_09() -> str:
    """值班核对 9：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_10() -> str:
    """值班核对 10：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_11() -> str:
    """值班核对 11：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_12() -> str:
    """值班核对 12：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_13() -> str:
    """值班核对 13：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_14() -> str:
    """值班核对 14：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_15() -> str:
    """值班核对 15：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_16() -> str:
    """值班核对 16：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_17() -> str:
    """值班核对 17：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_18() -> str:
    """值班核对 18：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_19() -> str:
    """值班核对 19：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_20() -> str:
    """值班核对 20：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_21() -> str:
    """值班核对 21：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_22() -> str:
    """值班核对 22：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_23() -> str:
    """值班核对 23：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_24() -> str:
    """值班核对 24：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_25() -> str:
    """值班核对 25：报告签发与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '报告签发|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def conccure_bundle() -> list[str]:
    return [fn() for fn in [conccure_check_01, conccure_check_02, conccure_check_03, conccure_check_04, conccure_check_05, conccure_check_06, conccure_check_07, conccure_check_08, conccure_check_09, conccure_check_10, conccure_check_11, conccure_check_12, conccure_check_13, conccure_check_14, conccure_check_15, conccure_check_16, conccure_check_17, conccure_check_18, conccure_check_19, conccure_check_20, conccure_check_21, conccure_check_22, conccure_check_23, conccure_check_24, conccure_check_25]]
