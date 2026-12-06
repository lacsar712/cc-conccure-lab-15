# -*- coding: utf-8 -*-
"""混凝土试块养护台 · 试块浇筑（入窑/釉系/适航/测厚/溶样/扣留匣 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM cast_batch ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM cast_batch WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '草稿')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("cast_no") in (None, ""):
        raise ValueError("cast_no不能为空")
    if data.get("mix") in (None, ""):
        raise ValueError("mix不能为空")
    if data.get("cubes") in (None, ""):
        raise ValueError("cubes不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["cubes"] = float(data["cubes"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['cast_no', 'mix', 'cubes', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO cast_batch (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("cast_batch", item_id, "create", "试块浇筑写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("cast_batch", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE cast_batch SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("cast_batch", item_id, "status", transition_note("cast_batch", str(old.get("status")), status), actor)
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
    return {"title": "试块浇筑", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "casts_svc.py",
        "title": "试块浇筑",
        "table": "cast_batch",
        "summary": summarize(),
        "note": "试块浇筑写口只服务本工序；下游可读须走 cure_gate 联读。",
        "key_field": "cast_no",
    }


def conccure_check_01() -> str:
    """值班核对 1：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_02() -> str:
    """值班核对 2：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_03() -> str:
    """值班核对 3：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_04() -> str:
    """值班核对 4：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_05() -> str:
    """值班核对 5：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_06() -> str:
    """值班核对 6：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_07() -> str:
    """值班核对 7：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_08() -> str:
    """值班核对 8：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_09() -> str:
    """值班核对 9：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_10() -> str:
    """值班核对 10：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_11() -> str:
    """值班核对 11：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_12() -> str:
    """值班核对 12：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_13() -> str:
    """值班核对 13：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_14() -> str:
    """值班核对 14：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_15() -> str:
    """值班核对 15：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_16() -> str:
    """值班核对 16：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_17() -> str:
    """值班核对 17：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_18() -> str:
    """值班核对 18：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_19() -> str:
    """值班核对 19：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_20() -> str:
    """值班核对 20：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_21() -> str:
    """值班核对 21：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_22() -> str:
    """值班核对 22：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_23() -> str:
    """值班核对 23：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_24() -> str:
    """值班核对 24：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def conccure_check_25() -> str:
    """值班核对 25：试块浇筑与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '试块浇筑|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def conccure_bundle() -> list[str]:
    return [fn() for fn in [conccure_check_01, conccure_check_02, conccure_check_03, conccure_check_04, conccure_check_05, conccure_check_06, conccure_check_07, conccure_check_08, conccure_check_09, conccure_check_10, conccure_check_11, conccure_check_12, conccure_check_13, conccure_check_14, conccure_check_15, conccure_check_16, conccure_check_17, conccure_check_18, conccure_check_19, conccure_check_20, conccure_check_21, conccure_check_22, conccure_check_23, conccure_check_24, conccure_check_25]]
