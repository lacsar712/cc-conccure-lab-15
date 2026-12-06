# -*- coding: utf-8 -*-
"""混凝土试块养护台 · 行业规则册（功能题切口预留）。"""
from __future__ import annotations
from typing import Any

CHAIN = '试块浇筑 → 拆模编号 → 标养入池 → 同条件养护 → 抗压破型 → 强度评定 → 龄期台账 → 报告签发'
FORBID = '入窑/釉系/适航/测厚/溶样/扣留匣'
PRODUCT = 'cc-conccure-lab'

def rule_casts_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """试块浇筑入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    return {
        "step": 1,
        "slug": 'casts',
        "title": '试块浇筑',
        "table": 'cast_batch',
        "status": status,
        "default_status": '草稿',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_casts_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """试块浇筑阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_casts_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("试块浇筑仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("试块浇筑失败档禁止签发类写口")
    return out

def rule_demolds_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """拆模编号入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '试拆')
    return {
        "step": 2,
        "slug": 'demolds',
        "title": '拆模编号',
        "table": 'demold_mark',
        "status": status,
        "default_status": '试拆',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_demolds_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """拆模编号阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_demolds_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("拆模编号仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("拆模编号失败档禁止签发类写口")
    return out

def rule_pools_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """标养入池入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待入')
    return {
        "step": 3,
        "slug": 'pools',
        "title": '标养入池',
        "table": 'std_pool',
        "status": status,
        "default_status": '待入',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_pools_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """标养入池阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_pools_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("标养入池仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("标养入池失败档禁止签发类写口")
    return out

def rule_fields_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """同条件养护入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未齐')
    return {
        "step": 4,
        "slug": 'fields',
        "title": '同条件养护',
        "table": 'field_cure',
        "status": status,
        "default_status": '未齐',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_fields_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """同条件养护阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_fields_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("同条件养护仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("同条件养护失败档禁止签发类写口")
    return out

def rule_breaks_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """抗压破型入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未记')
    return {
        "step": 5,
        "slug": 'breaks',
        "title": '抗压破型',
        "table": 'break_test',
        "status": status,
        "default_status": '未记',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_breaks_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """抗压破型阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_breaks_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("抗压破型仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("抗压破型失败档禁止签发类写口")
    return out

def rule_grades_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """强度评定入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未评')
    return {
        "step": 6,
        "slug": 'grades',
        "title": '强度评定',
        "table": 'strength_grade',
        "status": status,
        "default_status": '未评',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_grades_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """强度评定阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_grades_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("强度评定仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("强度评定失败档禁止签发类写口")
    return out

def rule_ages_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """龄期台账入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待记')
    return {
        "step": 7,
        "slug": 'ages',
        "title": '龄期台账',
        "table": 'age_ledger',
        "status": status,
        "default_status": '待记',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_ages_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """龄期台账阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_ages_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("龄期台账仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("龄期台账失败档禁止签发类写口")
    return out

def rule_reports_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """报告签发入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    return {
        "step": 8,
        "slug": 'reports',
        "title": '报告签发',
        "table": 'report_issue',
        "status": status,
        "default_status": '草稿',
        "hint": f"{title}当前态={{status}}；主链={{CHAIN}}",
    }

def rule_reports_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """报告签发阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_reports_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("报告签发仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("报告签发失败档禁止签发类写口")
    return out

def all_rule_entries() -> list[dict[str, Any]]:
    return [
        rule_casts_entry(),
        rule_demolds_entry(),
        rule_pools_entry(),
        rule_fields_entry(),
        rule_breaks_entry(),
        rule_grades_entry(),
        rule_ages_entry(),
        rule_reports_entry(),
    ]

def rules_bundle() -> dict[str, Any]:
    return {
        "product": PRODUCT,
        "chain": CHAIN,
        "forbid": FORBID,
        "entries": all_rule_entries(),
    }

