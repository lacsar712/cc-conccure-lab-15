# -*- coding: utf-8 -*-
"""联读门闩 · 混凝土试块养护台。"""
from __future__ import annotations
from typing import Any
from db import connect


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "casts": conn.execute("SELECT * FROM cast_batch ORDER BY id DESC LIMIT 8").fetchall(),
        "demolds": conn.execute("SELECT * FROM demold_mark ORDER BY id DESC LIMIT 8").fetchall(),
        "pools": conn.execute("SELECT * FROM std_pool ORDER BY id DESC LIMIT 8").fetchall(),
        "fields": conn.execute("SELECT * FROM field_cure ORDER BY id DESC LIMIT 8").fetchall(),
        "breaks": conn.execute("SELECT * FROM break_test ORDER BY id DESC LIMIT 8").fetchall(),
        "grades": conn.execute("SELECT * FROM strength_grade ORDER BY id DESC LIMIT 8").fetchall(),
        "ages": conn.execute("SELECT * FROM age_ledger ORDER BY id DESC LIMIT 8").fetchall(),
        "reports": conn.execute("SELECT * FROM report_issue ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（基线占位，功能题再钉门闩）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '混凝土试块养护台', "triage": t, "chain": '试块浇筑 → 拆模编号 → 标养入池 → 同条件养护 → 抗压破型 → 强度评定 → 龄期台账 → 报告签发', "rules": rules_bundle()}
