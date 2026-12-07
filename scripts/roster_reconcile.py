#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""名册快照与活表跨表双写联查账实对账（conccure-15 交付物之二）。

做什么
------
直接调用后端唯一权威服务 `services.roster_svc.reconcile()`，一次联查：

1. 旁路账册 `roster_freeze_ledger`（冻结/升正/签发意图流水）的动作与结果分布；
2. 每本名册包 `roster_snapshot` ↔ 条目 `roster_snapshot_item`：
   条目数、SHA-256 内容哈希是否自洽；
3. 签发键 `roster_issue_binding` ↔ 名册包 ↔ `report_issue` 状态：
   孤儿账册、坏绑定（指向缺失/残缺/哈希不符快照）、绑定与报告状态不一致；
4. 正式齐套快照 vs 七段活表的跨表漂移（冻结后活表改动不进包，漂移应被列示，
   例如 grades.mpa 42.0→77.7、ages.days 28→60）。

用法
----
    python3 scripts/roster_reconcile.py --data-dir /tmp/cc-e2e-data [--out /tmp/roster-evidence/reconcile.json]
    CONCCURE_DATA=/data python3 scripts/roster_reconcile.py

退出码：integrity_ok 为真（且未加 --strict-drift 或无活表漂移）→ 0，否则 1。
脚本只依赖标准库 + 仓库 backend 代码；用系统 python3 亦可运行。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def main() -> int:
    ap = argparse.ArgumentParser(description="名册快照 × 旁路账册 × 签发键 × 活表 账实对账")
    ap.add_argument("--data-dir", default=os.environ.get("CONCCURE_DATA", "/data"),
                    help="SQLite 数据目录（内含 conccure.sqlite3），默认 $CONCCURE_DATA 或 /data")
    ap.add_argument("--out", default=None, help="对账 JSON 同时写入该文件")
    ap.add_argument("--no-live-drift", action="store_true", help="跳过快照 vs 活表漂移比对")
    ap.add_argument("--strict-drift", action="store_true",
                    help="存在活表漂移也视为对账失败（默认漂移只列示、不影响 integrity_ok）")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    if not (data_dir / "conccure.sqlite3").is_file():
        print(f"[FATAL] 数据目录下找不到 conccure.sqlite3: {data_dir}", file=sys.stderr)
        return 2

    # db.DATA / db.DB_PATH 在 import db 时按 CONCCURE_DATA 定型，必须先设环境。
    os.environ["CONCCURE_DATA"] = str(data_dir)
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))

    from services import roster_svc  # noqa: E402

    report = roster_svc.reconcile(include_live_drift=not args.no_live_drift)
    text = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    print(text)

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"\n[evidence] 对账 JSON 已写入 {out}", file=sys.stderr)

    problems: list[str] = []
    if not report.get("integrity_ok"):
        problems.append("integrity_ok=false（存在孤儿账册/坏绑定/状态不一致/哈希不符）")
    if args.strict_drift and report.get("live_drift"):
        problems.append(f"strict-drift：发现 {len(report['live_drift'])} 处快照↔活表漂移")

    print("\n" + "=" * 64)
    if problems:
        for p in problems:
            print("[RECONCILE FAIL] " + p)
        return 1
    print(f"[RECONCILE OK] integrity_ok=true；名册 {len(report.get('snapshots', []))} 本；"
          f"账册 {report.get('ledger', {}).get('count', 0)} 条；"
          f"签发键 {report.get('bindings', {}).get('count', 0)} 个；"
          f"活表漂移 {len(report.get('live_drift', []))} 处（已列示，属预期分轨）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
