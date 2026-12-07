#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""名册冻结并发双请求脚本（conccure-15 交付物之一）。

目的
----
复现并钉死“争用失败测双冻结双册”：对同一份整本名册、同一个幂等冻结键
(track=formal, freeze_key=report:<report_no>) 同时发起 N 个
`POST /api/roster/freeze`（Barrier 齐发），验证：

1. 所有请求都被服务端接受（200），且返回同一个 snapshot_id / snapshot_no；
2. 服务端 `roster_snapshot` 中该 (track, freeze_key) 只有 **1 本**正式册
   （UNIQUE(track, freeze_key) + BEGIN IMMEDIATE + 幂等回读）；
3. 该册的 `roster_snapshot_item` 恰为七段 7 行条目；
4. 旁路账册 `roster_freeze_ledger` 留下每次意图（freeze=complete / existing），
   但账册条数不等于册数——双写留痕，不双册；
5. 冻结后签章灯为 ready 不亮（尚未签发），随后可走签发挂键。

脚本自带一份对齐全链夹具（直接写 SQLite，键名带 --prefix），
因此可对一台刚 boot（自带残册种子 REPO-08）的真实服务器直接运行。

仅用 Python 标准库；可用系统 python3 运行：
    python3 scripts/roster_freeze_race.py \
        --base-url http://127.0.0.1:14214 \
        --db-path /tmp/cc-e2e-data/conccure.sqlite3 \
        --requests 4 --prefix RACE01

退出码：全部断言通过 0，否则 1。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_BASE = "http://127.0.0.1:14200"
DEFAULT_DB_CANDIDATES = [
    (Path(os.environ["CONCCURE_DATA"]) / "conccure.sqlite3") if os.environ.get("CONCCURE_DATA") else None,
    Path("/data/conccure.sqlite3"),
    Path("/tmp/cc-e2e-data/conccure.sqlite3"),
]
DEFAULT_DB_CANDIDATES = [p for p in DEFAULT_DB_CANDIDATES if p is not None]


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# HTTP（纯 stdlib）
# ---------------------------------------------------------------------------
def http_request(method: str, url: str, *, token: str | None = None,
                 body: dict | None = None, timeout: float = 30.0):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-Conccure-Token"] = token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {"_raw": raw}
            return resp.status, payload
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"error": raw}
        return exc.code, payload
    except urllib.error.URLError as exc:
        return 0, {"error": f"无法连接 {url}: {exc.reason}"}


def login(base_url: str, username: str, password: str) -> str:
    status, data = http_request("POST", base_url.rstrip("/") + "/api/login",
                               body={"username": username, "password": password})
    if status != 200 or not data.get("token"):
        raise RuntimeError(f"登录失败 status={status} payload={json.dumps(data, ensure_ascii=False)}")
    return data["token"]


# ---------------------------------------------------------------------------
# 自带对齐全链夹具（与 tests/_roster_kit.insert_full_chain 同构）
# ---------------------------------------------------------------------------
def seed_aligned_chain(db_path: str, prefix: str) -> dict:
    report_no = f"REPO-{prefix}-1"
    keys = {
        "prefix": prefix,
        "cast_no": f"CAST-{prefix}-1",
        "demold_no": f"DEMO-{prefix}-1",
        "pool_no": f"POOL-{prefix}-1",
        "field_no": f"FIELD-{prefix}-1",
        "break_no": f"BREAK-{prefix}-1",
        "grade_no": f"GRADE-{prefix}-1",
        "age_no": f"AGE-{prefix}-1",
        "report_no": report_no,
        "doc_code": f"DOC-{prefix}-1",
        "freeze_key": f"report:{report_no}",
    }
    con = sqlite3.connect(db_path, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout=20000")
        exists = con.execute("SELECT id FROM report_issue WHERE report_no=?", (report_no,)).fetchone()
        if exists:
            keys["seeded"] = False
            return keys
        ts = _now()

        def ins(table, cols, vals):
            ph = ", ".join("?" for _ in cols)
            cur = con.execute(
                f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({ph})", vals
            )
            return int(cur.lastrowid)

        ins("cast_batch",
            ["cast_no", "mix", "cubes", "status", "note", "actor", "created_at", "updated_at"],
            [keys["cast_no"], f"MIX-{prefix}", 12.0, "已完成", "race-cast", "race-script", ts, ts])
        ins("demold_mark",
            ["demold_no", "cast_no", "mark_code", "status", "note", "actor", "created_at", "updated_at"],
            [keys["demold_no"], keys["cast_no"], f"MARK-{prefix}", "已完成", "race-demold",
             "race-script", ts, ts])
        ins("std_pool",
            ["pool_no", "demold_no", "pool_c", "status", "note", "actor", "created_at", "updated_at"],
            [keys["pool_no"], keys["demold_no"], 20.0, "已完成", "race-pool", "race-script", ts, ts])
        ins("field_cure",
            ["field_no", "pool_no", "site_c", "status", "note", "actor", "created_at", "updated_at"],
            [keys["field_no"], keys["pool_no"], 21.0, "已完成", "race-field", "race-script", ts, ts])
        ins("break_test",
            ["break_no", "field_no", "kn", "status", "note", "actor", "created_at", "updated_at"],
            [keys["break_no"], keys["field_no"], 520.0, "已完成", "race-break", "race-script", ts, ts])
        ins("strength_grade",
            ["grade_no", "break_no", "mpa", "status", "note", "actor", "created_at", "updated_at"],
            [keys["grade_no"], keys["break_no"], 42.0, "正式", "race-grade-frozen-baseline",
             "race-script", ts, ts])
        ins("age_ledger",
            ["age_no", "grade_no", "days", "status", "note", "actor", "created_at", "updated_at"],
            [keys["age_no"], keys["grade_no"], 28.0, "正式", "race-age-frozen-baseline",
             "race-script", ts, ts])
        ins("report_issue",
            ["report_no", "age_no", "doc_code", "status", "note", "actor", "created_at", "updated_at"],
            [report_no, keys["age_no"], keys["doc_code"], "草稿", "race-report",
             "race-script", ts, ts])
        con.commit()
        keys["seeded"] = True
        return keys
    finally:
        con.close()


# ---------------------------------------------------------------------------
# 并发请求
# ---------------------------------------------------------------------------
def fire_concurrent_freeze(base_url: str, token: str, body: dict, n: int):
    barrier = threading.Barrier(n)
    results: list[dict] = [None] * n

    def worker(i: int):
        barrier.wait()  # 尽量同一时刻齐发，制造真正的争用
        t0 = time.perf_counter()
        status, payload = http_request(
            "POST", base_url.rstrip("/") + "/api/roster/freeze", token=token, body=body
        )
        results[i] = {
            "index": i,
            "status": status,
            "ms": int((time.perf_counter() - t0) * 1000),
            "snapshot_id": (payload.get("snapshot") or {}).get("snapshot_id")
                           or (payload.get("snapshot") or {}).get("id"),
            "snapshot_no": (payload.get("snapshot") or {}).get("snapshot_no"),
            "idempotent": (payload.get("snapshot") or {}).get("idempotent"),
            "complete": (payload.get("snapshot") or {}).get("complete"),
            "error": payload.get("error"),
            "code": payload.get("code"),
        }

    threads = [threading.Thread(target=worker, args=(i,), name=f"freeze-{i}") for i in range(n)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return results, elapsed_ms


def db_verify(db_path: str, keys: dict, n_requests: int) -> dict:
    con = sqlite3.connect(db_path, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        fk = keys["freeze_key"]
        snaps = con.execute(
            "SELECT id, snapshot_no, track, freeze_key, complete, item_count, content_hash "
            "FROM roster_snapshot WHERE track='formal' AND freeze_key=? ORDER BY id",
            (fk,),
        ).fetchall()
        snap_count = len(snaps)
        item_counts = []
        for s in snaps:
            n_items = con.execute(
                "SELECT COUNT(*) AS c FROM roster_snapshot_item WHERE snapshot_id=?", (s["id"],)
            ).fetchone()["c"]
            item_counts.append(n_items)
        ledger = con.execute(
            "SELECT action, result, COUNT(*) AS c FROM roster_freeze_ledger "
            "WHERE freeze_key=? GROUP BY action, result ORDER BY action, result",
            (fk,),
        ).fetchall()
        ledger_rows = [dict(r) for r in ledger]
        ledger_total = sum(r["c"] for r in ledger_rows)
        bindings = con.execute(
            "SELECT COUNT(*) AS c FROM roster_issue_binding WHERE freeze_key=?", (fk,)
        ).fetchone()["c"]
        return {
            "snapshot_count": snap_count,
            "snapshots": [dict(s) for s in snaps],
            "item_counts": item_counts,
            "ledger_groups": ledger_rows,
            "ledger_total": ledger_total,
            "binding_count": bindings,
            "requests": n_requests,
        }
    finally:
        con.close()


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="名册冻结并发双请求争用脚本（双冻结不双册）")
    ap.add_argument("--base-url", default=os.environ.get("CONCCURE_BASE_URL", DEFAULT_BASE))
    ap.add_argument("--db-path", default=next((p for p in DEFAULT_DB_CANDIDATES if p and Path(p).exists()),
                                             "/data/conccure.sqlite3"),
                    help="服务器正在使用的 conccure.sqlite3 路径（用于夹具直插与库内核验）")
    ap.add_argument("--username", default=os.environ.get("CONCCURE_USER", "dispatcher"))
    ap.add_argument("--password", default=os.environ.get("CONCCURE_PASS", "conccure"))
    ap.add_argument("--prefix", default="RACE" + datetime.now().strftime("%m%d%H%M%S"))
    ap.add_argument("--report-no", default=None, help="复用已存在的对齐报告号（跳过夹具插入）")
    ap.add_argument("--requests", type=int, default=2, help="并发请求数（任务要求双请求，默认 2）")
    ap.add_argument("--out", default=None, help="把完整 JSON 证据写入该路径")
    args = ap.parse_args()

    evidence = {"started_at": _now(), "args": vars(args), "checks": [], "ok": False}

    def check(name: str, ok: bool, detail):
        evidence["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name} :: {detail}")

    if args.requests < 2:
        print("--requests 必须 >= 2（争用双请求）", file=sys.stderr)
        return 2

    db_path = Path(args.db_path)
    if not db_path.is_file():
        print(f"找不到数据库文件 {db_path}；请用 --db-path 指向服务器的 conccure.sqlite3"
              f"（或先以 CONCCURE_DATA 启动服务器）。", file=sys.stderr)
        return 2

    # 1) 夹具
    if args.report_no:
        keys = {"prefix": args.prefix, "report_no": args.report_no,
                "freeze_key": f"report:{args.report_no}", "seeded": False}
        print(f"[setup] 复用报告 {args.report_no}（不插入夹具）")
    else:
        keys = seed_aligned_chain(str(db_path), args.prefix)
        print(f"[setup] 对齐全链夹具 prefix={args.prefix} report={keys['report_no']} "
              f"seeded={keys['seeded']} db={db_path}")
    evidence["fixture"] = keys

    # 2) 登录
    try:
        token = login(args.base_url, args.username, args.password)
        print(f"[login] {args.username} @ {args.base_url} token={token[:12]}…")
    except Exception as exc:  # noqa: BLE001
        print(f"[FATAL] {exc}", file=sys.stderr)
        evidence["fatal"] = str(exc)
        _write_out(args.out, evidence)
        return 1

    # 3) 齐发并发冻结（同一 freeze_key）
    body = {
        "report_no": keys["report_no"],
        "track": "formal",
        "freeze_key": keys["freeze_key"],
        "note": f"roster_freeze_race.py {args.requests} 并发争用 {_now()}",
    }
    results, elapsed_ms = fire_concurrent_freeze(args.base_url, token, body, args.requests)
    evidence["race"] = {"elapsed_ms": elapsed_ms, "results": results}
    print(f"[race] {args.requests} 个请求 Barrier 齐发，总耗时 {elapsed_ms}ms")
    for r in results:
        print(f"  - worker#{r['index']}: HTTP {r['status']} {r['ms']}ms "
              f"snapshot_id={r['snapshot_id']} no={r['snapshot_no']} "
              f"idempotent={r['idempotent']} complete={r['complete']} "
              + (f"error={r['error']}" if r["error"] else ""))

    # 4) HTTP 层断言
    all_200 = all(r["status"] == 200 for r in results)
    check("全部并发冻结请求 HTTP 200", all_200,
          [{"i": r["index"], "status": r["status"], "error": r["error"]} for r in results])

    ids = {r["snapshot_id"] for r in results if r["snapshot_id"] is not None}
    check("所有响应指向同一个 snapshot_id（双冻结不双册）", len(ids) == 1,
          f"distinct_snapshot_ids={sorted(ids)}")

    completes = {int(r["complete"] or 0) for r in results}
    check("并发冻结册齐套 complete=1", completes == {1}, f"complete_values={sorted(completes)}")

    # 5) 库内核验
    dbv = db_verify(str(db_path), keys, args.requests)
    evidence["db_verify"] = dbv
    check("库内 formal 同 freeze_key 名册恰好 1 本", dbv["snapshot_count"] == 1,
          f"snapshot_count={dbv['snapshot_count']}")
    check("名册条目恰好 7 行（七段整链）", dbv["item_counts"] == [7],
          f"item_counts={dbv['item_counts']}")
    check("争用后无签发绑定（仅冻结，未签发）", dbv["binding_count"] == 0,
          f"binding_count={dbv['binding_count']}")
    check("旁路账册逐请求留痕（>= 请求数，含 existing/complete）",
          dbv["ledger_total"] >= args.requests,
          f"ledger_total={dbv['ledger_total']} groups={dbv['ledger_groups']}")

    # 6) 灯态：已冻结未签发 → ready=true lit=false
    st_status, st = http_request(
        "GET", args.base_url.rstrip("/") + "/api/roster/seal-state?"
        + f"report_no={urllib.parse.quote(keys['report_no'])}", token=token)
    evidence["seal_state_after_race"] = st
    check("冻结后签章灯 ready 但不亮（state=frozen）",
          st_status == 200 and st.get("ready") is True and st.get("lit") is False
          and st.get("state") == "frozen",
          f"http={st_status} state={st.get('state')} ready={st.get('ready')} lit={st.get('lit')}")

    evidence["ok"] = all(c["ok"] for c in evidence["checks"])
    _write_out(args.out, evidence)
    print("\n" + ("=" * 64))
    if evidence["ok"]:
        print(f"RACE PASS：{args.requests} 并发冻结 → 唯一名册 {keys['freeze_key']}，七段 7 条，账册留痕 {dbv['ledger_total']} 行")
        return 0
    print("RACE FAIL：存在未通过断言，见上方 [FAIL] 与证据 JSON：" + str(args.out))
    return 1


def _write_out(path: str | None, evidence: dict) -> None:
    if not path:
        return
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"[evidence] 完整 JSON 已写入 {out}")


if __name__ == "__main__":
    sys.exit(main())
