# -*- coding: utf-8 -*-
"""混凝土试块养护台 · 同条件养护（入窑/釉系/适航/测厚/溶样/扣留匣 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM field_cure ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM field_cure WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '未齐')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("field_no") in (None, ""):
        raise ValueError("field_no不能为空")
    if data.get("pool_no") in (None, ""):
        raise ValueError("pool_no不能为空")
    if data.get("site_c") in (None, ""):
        raise ValueError("site_c不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["site_c"] = float(data["site_c"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['field_no', 'pool_no', 'site_c', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO field_cure (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("field_cure", item_id, "create", "同条件养护写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("field_cure", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE field_cure SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("field_cure", item_id, "status", transition_note("field_cure", str(old.get("status")), status), actor)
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
    return {"title": "同条件养护", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "fields_svc.py",
        "title": "同条件养护",
        "table": "field_cure",
        "summary": summarize(),
        "note": "同条件养护写口只服务本工序；下游可读须走 cure_gate 联读。",
        "key_field": "field_no",
    }


def conccure_check_01() -> str:
    """值班核对 1：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_02() -> str:
    """值班核对 2：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_03() -> str:
    """值班核对 3：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_04() -> str:
    """值班核对 4：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_05() -> str:
    """值班核对 5：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_06() -> str:
    """值班核对 6：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_07() -> str:
    """值班核对 7：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_08() -> str:
    """值班核对 8：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_09() -> str:
    """值班核对 9：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_10() -> str:
    """值班核对 10：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_11() -> str:
    """值班核对 11：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_12() -> str:
    """值班核对 12：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_13() -> str:
    """值班核对 13：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_14() -> str:
    """值班核对 14：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_15() -> str:
    """值班核对 15：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_16() -> str:
    """值班核对 16：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_17() -> str:
    """值班核对 17：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_18() -> str:
    """值班核对 18：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_19() -> str:
    """值班核对 19：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_20() -> str:
    """值班核对 20：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_21() -> str:
    """值班核对 21：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_22() -> str:
    """值班核对 22：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_23() -> str:
    """值班核对 23：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_24() -> str:
    """值班核对 24：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_25() -> str:
    """值班核对 25：同条件养护与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '同条件养护|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def conccure_bundle() -> list[str]:
    return [fn() for fn in [conccure_check_01, conccure_check_02, conccure_check_03, conccure_check_04, conccure_check_05, conccure_check_06, conccure_check_07, conccure_check_08, conccure_check_09, conccure_check_10, conccure_check_11, conccure_check_12, conccure_check_13, conccure_check_14, conccure_check_15, conccure_check_16, conccure_check_17, conccure_check_18, conccure_check_19, conccure_check_20, conccure_check_21, conccure_check_22, conccure_check_23, conccure_check_24, conccure_check_25]]
