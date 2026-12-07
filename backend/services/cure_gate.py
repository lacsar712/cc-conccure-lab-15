# -*- coding: utf-8 -*-
"""联读门闩 · 混凝土试块养护台。

conccure-15：联读不再只按“各表有没有行”判绿（那会把错链残册当齐套）。
新增 roster_gate：出证口径只认 roster_svc 的正式齐套快照/有效签发键，
并把“缺名册快照 / 名册残缺 / 签发键悬空”纳入阻断队列与联读 readiness。
"""
from __future__ import annotations
from typing import Any

from db import connect
from services import roster_svc


def roster_gate(ref: str = "") -> dict[str, Any]:
    """名册门闩：按 ref（report_no/age_no/freeze_key）或全量报告逐 scope 判齐套。"""
    ref = (ref or "").strip()
    targets: list[dict[str, str | None]] = []
    if ref:
        targets.append(roster_svc.resolve_scope(ref))
    else:
        with connect() as conn:
            reps = conn.execute(
                "SELECT report_no, age_no FROM report_issue ORDER BY id"
            ).fetchall()
        for r in reps:
            targets.append({
                "report_no": r["report_no"],
                "age_no": r["age_no"],
                "freeze_key": f"report:{r['report_no']}",
            })

    scopes: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    for t in targets:
        report_no = t.get("report_no")
        freeze_key = t.get("freeze_key")
        st = roster_svc.seal_state(report_no=report_no, freeze_key=freeze_key)
        ok = bool(st.get("lit") or st.get("ready"))
        scope_ref = report_no or t.get("age_no") or freeze_key or ref or "全量"
        scopes.append({
            "ref": scope_ref,
            "report_no": report_no,
            "age_no": t.get("age_no"),
            "freeze_key": freeze_key,
            "state": st.get("state"),
            "code": st.get("code"),
            "ok": ok,
            "lit": bool(st.get("lit")),
            "complete": bool(st.get("ready")),
            "snapshot_id": st.get("snapshot_id"),
            "seal_key": st.get("seal_key"),
            "detail": st.get("reason") or st.get("state"),
            "missing": st.get("missing") or [],
        })
        checks.append({
            "title": f"名册:{scope_ref}",
            "ok": ok,
            "detail": ("名册齐套" if ok else "缺名册快照/名册残缺") + f" · 态={st.get('state')} · {st.get('code') or ''}",
        })
    return {
        "ref": ref,
        "all_green": all(s["ok"] for s in scopes) if scopes else True,
        "scopes": scopes,
        "checks": checks,
    }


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
    roster = roster_gate(ref)
    checks.extend(roster["checks"])
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "rules": rules_bundle(),
        "roster": roster,
        "readiness": {
            "summary_zh": "联读齐套概览：活表有行仅为基线；出证口径以名册快照门闩为准（缺快照/残册即红）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            kind = "缺名册快照" if str(c["title"]).startswith("名册:") else "缺册"
            items.append({"kind": kind, "ref": c["title"], "text": c["detail"]})
    rg = snap.get("roster") or roster_gate("")
    for s in rg.get("scopes", []):
        if not s["ok"]:
            items.append({
                "kind": "名册门闩",
                "ref": s.get("report_no") or s.get("ref"),
                "text": f"{s.get('detail')}（{s.get('code')}）；冻结整本名册后方可签发",
            })
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '混凝土试块养护台', "triage": t, "chain": '试块浇筑 → 拆模编号 → 标养入池 → 同条件养护 → 抗压破型 → 强度评定 → 龄期台账 → 报告签发', "rules": rules_bundle()}
