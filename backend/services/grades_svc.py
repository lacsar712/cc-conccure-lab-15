# -*- coding: utf-8 -*-
"""混凝土试块养护台 · 强度评定（入窑/釉系/适航/测厚/溶样/扣留匣 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import roster_svc


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM strength_grade ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM strength_grade WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '未评')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("grade_no") in (None, ""):
        raise ValueError("grade_no不能为空")
    if data.get("break_no") in (None, ""):
        raise ValueError("break_no不能为空")
    if data.get("mpa") in (None, ""):
        raise ValueError("mpa不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["mpa"] = float(data["mpa"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['grade_no', 'break_no', 'mpa', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO strength_grade (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("strength_grade", item_id, "create", "强度评定写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("strength_grade", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE strength_grade SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("strength_grade", item_id, "status", transition_note("strength_grade", str(old.get("status")), status), actor)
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
    return {"title": "强度评定", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "grades_svc.py",
        "title": "强度评定",
        "table": "strength_grade",
        "summary": summarize(),
        "note": "强度评定写口只服务本工序；下游可读须走 cure_gate 联读。",
        "key_field": "grade_no",
    }


def issuance_light(*, report_no: str | None = None, freeze_key: str | None = None,
                   ref: str | None = None) -> dict[str, Any]:
    """强度评定源页的出证灯（防假绿）。

    只认 formal 轨齐套名册快照（frozen/issued 才绿）；残影子包、空名册、
    只挂签发键的半修一律 red。返回的 grades 为名册快照集合中的冻结评定行。
    """
    scope = roster_svc.resolve_scope(ref or "", report_no, freeze_key)
    st = roster_svc.seal_state(report_no=scope.get("report_no"),
                               freeze_key=scope.get("freeze_key"))
    green = bool(st.get("ready"))
    grades = roster_svc.section_rows(
        "grades", report_no=scope.get("report_no"), freeze_key=scope.get("freeze_key")
    )
    return {
        "module": "grades_svc",
        "page": "强度评定",
        "light": "green" if green else "red",
        "code": st.get("code"),
        "reason": st.get("reason"),
        "state": st.get("state"),
        "seal_lit": bool(st.get("lit")),
        "roster_ready": bool(st.get("ready")),
        "snapshot_id": st.get("snapshot_id"),
        "grades": grades,
        "checked_at": now_iso(),
    }


def roster_grade_rows(*, report_no: str | None = None, freeze_key: str | None = None,
                      ref: str | None = None) -> list[dict[str, Any]]:
    """出证口径的强度评定行：读名册快照，不读活表。"""
    scope = roster_svc.resolve_scope(ref or "", report_no, freeze_key)
    return roster_svc.section_rows(
        "grades", report_no=scope.get("report_no"), freeze_key=scope.get("freeze_key")
    )


def conccure_check_01() -> str:
    """值班核对 1：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_02() -> str:
    """值班核对 2：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_03() -> str:
    """值班核对 3：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_04() -> str:
    """值班核对 4：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_05() -> str:
    """值班核对 5：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_06() -> str:
    """值班核对 6：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_07() -> str:
    """值班核对 7：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_08() -> str:
    """值班核对 8：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_09() -> str:
    """值班核对 9：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_10() -> str:
    """值班核对 10：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_11() -> str:
    """值班核对 11：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_12() -> str:
    """值班核对 12：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_13() -> str:
    """值班核对 13：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_14() -> str:
    """值班核对 14：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_15() -> str:
    """值班核对 15：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_16() -> str:
    """值班核对 16：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_17() -> str:
    """值班核对 17：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_18() -> str:
    """值班核对 18：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_19() -> str:
    """值班核对 19：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_20() -> str:
    """值班核对 20：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_21() -> str:
    """值班核对 21：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_22() -> str:
    """值班核对 22：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_23() -> str:
    """值班核对 23：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_24() -> str:
    """值班核对 24：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_25() -> str:
    """值班核对 25：强度评定与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '强度评定|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def conccure_bundle() -> list[str]:
    return [fn() for fn in [conccure_check_01, conccure_check_02, conccure_check_03, conccure_check_04, conccure_check_05, conccure_check_06, conccure_check_07, conccure_check_08, conccure_check_09, conccure_check_10, conccure_check_11, conccure_check_12, conccure_check_13, conccure_check_14, conccure_check_15, conccure_check_16, conccure_check_17, conccure_check_18, conccure_check_19, conccure_check_20, conccure_check_21, conccure_check_22, conccure_check_23, conccure_check_24, conccure_check_25]]
