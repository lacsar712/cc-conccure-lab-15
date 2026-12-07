# -*- coding: utf-8 -*-
"""评定名册快照服务 · conccure-15。

口径总纲（任务书）：
- 出证前必须冻住一份**整本名册**快照：沿主链业务键把
  龄期→强度评定→抗压破型→同条件养护→标养入池→拆模编号→试块浇筑 七段整链
  一次性装配成只读副本；缺任一环即“残册”，不得齐套。
- 甲路径（formal）：冻结/签发在同一写事务内落名册并挂签发键；残册整笔回滚，
  签发条数不涨、签章灯不亮。
- 乙路径（shadow）：冻结意图先写旁路账册 roster_freeze_ledger，并双写影子名册包；
  正式 report_issue 零改；影子齐套包升正（复制为 formal 册）后，出证只读名册集合，
  活表后续改动不进包。
- 并发：UNIQUE(track, freeze_key) + BEGIN IMMEDIATE + 幂等回读，双冻结不双册。
- 防假绿：任何灯态只认“已落库且 complete=1 且哈希自洽”的正式快照/绑定，
  绝不按活表行数或“只挂签发键”判绿。
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from typing import Any

from db import audit, connect, now_iso

TRACK_FORMAL = "formal"
TRACK_SHADOW = "shadow"
TRACKS = (TRACK_FORMAL, TRACK_SHADOW)

# 名册七段（冻结包内的固定顺序 = 主链逆序，从评定锚点回溯到浇筑）。
SECTION_ORDER = ["ages", "grades", "breaks", "fields", "pools", "demolds", "casts"]
SECTION_TITLE = {
    "casts": "试块浇筑",
    "demolds": "拆模编号",
    "pools": "标养入池",
    "fields": "同条件养护",
    "breaks": "抗压破型",
    "grades": "强度评定",
    "ages": "龄期台账",
}
SECTION_TABLE = {
    "casts": ("cast_batch", "cast_no"),
    "demolds": ("demold_mark", "demold_no"),
    "pools": ("std_pool", "pool_no"),
    "fields": ("field_cure", "field_no"),
    "breaks": ("break_test", "break_no"),
    "grades": ("strength_grade", "grade_no"),
    "ages": ("age_ledger", "age_no"),
}
# 沿链回溯：当前段行上的外键列 → 下一段（父工序）的表与业务键列。
CHAIN_WALK = [
    # (当前段, 当前行提供的链接列, 父段, 父表, 父业务键列)
    ("ages", "grade_no", "grades", "strength_grade", "grade_no"),
    ("grades", "break_no", "breaks", "break_test", "break_no"),
    ("breaks", "field_no", "fields", "field_cure", "field_no"),
    ("fields", "pool_no", "pools", "std_pool", "pool_no"),
    ("pools", "demold_no", "demolds", "demold_mark", "demold_no"),
    ("demolds", "cast_no", "casts", "cast_batch", "cast_no"),
]

ISSUED_STATUS = "已签发"


class RosterError(ValueError):
    """名册/签发口径错误；code 供 HTTP 与测试判别。"""

    def __init__(self, message: str, code: str = "ROSTER_ERROR", missing: list | None = None):
        super().__init__(message)
        self.code = code
        self.missing = missing or []


class RosterMissingError(RosterError):
    def __init__(self, message: str = "缺名册快照：出证前必须先冻结整本名册", code: str = "ROSTER_SNAPSHOT_MISSING", **kw):
        super().__init__(message, code=code, **kw)


class RosterIncompleteError(RosterError):
    def __init__(self, message: str = "名册残缺：七段主链未齐，禁止当齐套出证", code: str = "ROSTER_INCOMPLETE", **kw):
        super().__init__(message, code=code, **kw)


# ---------------------------------------------------------------------------
# 装配与哈希（纯读活表，不落库）
# ---------------------------------------------------------------------------

def _fetch_one(conn: sqlite3.Connection, table: str, key_col: str, key_val: Any) -> dict | None:
    row = conn.execute(
        f"SELECT * FROM {table} WHERE {key_col}=? ORDER BY id LIMIT 1", (key_val,)
    ).fetchone()
    return dict(row) if row else None


def build_package(conn: sqlite3.Connection, *, age_no: str) -> tuple[dict[str, list[dict]], list[dict]]:
    """从龄期锚点沿业务键回溯整条主链。

    返回 (sections, missing)。sections 每段至多一条锚定行（整本名册按报告作用域成册）；
    missing 逐环点名断链/空键/失败档。绝不按“表中有行”凑齐套。
    """
    sections: dict[str, list[dict]] = {s: [] for s in SECTION_ORDER}
    missing: list[dict] = []
    if age_no in (None, ""):
        missing.append({"stage": "age_ledger", "section": "ages", "key": age_no,
                        "reason": "报告未挂 age_no，缺少龄期台账锚点"})
        return sections, missing

    age = _fetch_one(conn, "age_ledger", "age_no", age_no)
    if not age:
        missing.append({"stage": "age_ledger", "section": "ages", "key": age_no,
                        "reason": f"龄期台账缺少 age_no={age_no}，名册无锚点"})
        return sections, missing
    sections["ages"] = [age]
    current = age

    for child_section, fk_col, parent_section, parent_table, parent_key_col in CHAIN_WALK:
        fk_val = current.get(fk_col)
        if fk_val is None or str(fk_val).strip() == "":
            missing.append({"stage": parent_table, "section": parent_section, "key": None,
                            "reason": f"{SECTION_TITLE[child_section]}行 {current.get(SECTION_TABLE[child_section][1])} "
                                      f"缺少链接列 {fk_col}"})
            break
        parent = _fetch_one(conn, parent_table, parent_key_col, fk_val)
        if not parent:
            missing.append({
                "stage": parent_table, "section": parent_section, "key": fk_val,
                "reason": f"断链：{child_section}.{fk_col}={fk_val} 在 {parent_table}.{parent_key_col} 无对应记录",
            })
            break
        sections[parent_section] = [parent]
        current = parent

    for sec in SECTION_ORDER:
        for row in sections[sec]:
            if str(row.get("status") or "") == "失败":
                missing.append({"stage": SECTION_TABLE[sec][0], "section": sec,
                                "key": row.get(SECTION_TABLE[sec][1]),
                                "reason": f"{SECTION_TITLE[sec]}记录为失败档，禁止入册出证"})
    return sections, missing


def canonical_row(row: dict[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def hash_package(sections: dict[str, list[dict]]) -> str:
    h = hashlib.sha256()
    for sec in SECTION_ORDER:
        key_col = SECTION_TABLE[sec][1]
        for row in sections.get(sec, []):
            h.update(sec.encode("utf-8"))
            h.update(str(row.get(key_col) or "").encode("utf-8"))
            h.update(canonical_row(row).encode("utf-8"))
    return h.hexdigest()


def _missing_text(missing: list[dict]) -> str:
    return "；".join(m.get("reason", str(m)) for m in missing) or "名册内容为空"


# ---------------------------------------------------------------------------
# 行→视图
# ---------------------------------------------------------------------------

def _snapshot_view(conn: sqlite3.Connection, header: sqlite3.Row | dict) -> dict[str, Any]:
    d = dict(header)
    item_rows = conn.execute(
        "SELECT * FROM roster_snapshot_item WHERE snapshot_id=? ORDER BY seq, id", (d["id"],)
    ).fetchall()
    items: list[dict[str, Any]] = []
    sections: dict[str, list[dict[str, Any]]] = {s: [] for s in SECTION_ORDER}
    for r in item_rows:
        it = dict(r)
        try:
            payload = json.loads(it["payload"])
        except Exception:
            payload = {"_raw": it["payload"]}
        it["payload"] = payload
        items.append({
            "id": it["id"],
            "section": it["section"],
            "row_key": it["row_key"],
            "source_id": it["source_id"],
            "seq": it["seq"],
            "payload": payload,
        })
        sections.setdefault(it["section"], []).append(payload)
    d["items"] = items
    d["sections"] = sections
    d["missing"] = json.loads(d.get("missing") or "[]")
    d["complete"] = int(d.get("complete") or 0)
    d["seal_ready"] = d["complete"] == 1
    d["snapshot_id"] = d["id"]
    return d


def get_snapshot(snapshot_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM roster_snapshot WHERE id=?", (snapshot_id,)).fetchone()
        if not row:
            return None
        return _snapshot_view(conn, row)


def find_snapshot(freeze_key: str | None = None, track: str = TRACK_FORMAL,
                  *, report_no: str | None = None) -> dict[str, Any] | None:
    with connect() as conn:
        row = None
        if freeze_key:
            row = conn.execute(
                "SELECT * FROM roster_snapshot WHERE track=? AND freeze_key=? ORDER BY id DESC LIMIT 1",
                (track, freeze_key),
            ).fetchone()
        if row is None and report_no:
            row = conn.execute(
                "SELECT * FROM roster_snapshot WHERE track=? AND report_no=? ORDER BY id DESC LIMIT 1",
                (track, report_no),
            ).fetchone()
        if not row:
            return None
        return _snapshot_view(conn, row)


def resolve_scope(ref: str = "", report_no: str | None = None,
                  freeze_key: str | None = None) -> dict[str, str | None]:
    """把页面传来的 ref（可能是 report_no / age_no / freeze_key）解析成统一作用域。"""
    ref = (ref or "").strip()
    with connect() as conn:
        if ref:
            r = conn.execute("SELECT report_no, age_no FROM report_issue WHERE report_no=?", (ref,)).fetchone()
            if r:
                return {"report_no": r["report_no"], "age_no": r["age_no"],
                        "freeze_key": f"report:{r['report_no']}"}
            a = conn.execute("SELECT age_no FROM age_ledger WHERE age_no=?", (ref,)).fetchone()
            if a:
                return {"report_no": None, "age_no": ref, "freeze_key": f"age:{ref}"}
        if report_no:
            r = conn.execute("SELECT report_no, age_no FROM report_issue WHERE report_no=?", (report_no,)).fetchone()
            if r:
                return {"report_no": r["report_no"], "age_no": r["age_no"],
                        "freeze_key": freeze_key or f"report:{r['report_no']}"}
        return {"report_no": report_no, "age_no": None, "freeze_key": freeze_key or (f"ref:{ref}" if ref else None)}


def verify_snapshot(snapshot_id: int) -> dict[str, Any]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM roster_snapshot WHERE id=?", (snapshot_id,)).fetchone()
        if not row:
            return {"ok": False, "snapshot_id": snapshot_id, "reason": "快照不存在"}
        actual_hash, n = _hash_of_items(conn, snapshot_id)
        ok = actual_hash == row["content_hash"] and n == int(row["item_count"])
        return {
            "ok": ok,
            "snapshot_id": snapshot_id,
            "snapshot_no": row["snapshot_no"],
            "expected_hash": row["content_hash"],
            "actual_hash": actual_hash,
            "stored_item_count": int(row["item_count"]),
            "actual_item_count": n,
        }


def _hash_of_items(conn: sqlite3.Connection, snapshot_id: int) -> tuple[str, int]:
    h = hashlib.sha256()
    rows = conn.execute(
        "SELECT section, row_key, payload FROM roster_snapshot_item WHERE snapshot_id=? ORDER BY seq, id",
        (snapshot_id,),
    ).fetchall()
    for it in rows:
        h.update(str(it["section"]).encode("utf-8"))
        h.update(str(it["row_key"]).encode("utf-8"))
        h.update(str(it["payload"]).encode("utf-8"))
    return h.hexdigest(), len(rows)


def _header_verified(conn: sqlite3.Connection, header: sqlite3.Row) -> bool:
    actual_hash, n = _hash_of_items(conn, header["id"])
    return actual_hash == header["content_hash"] and n == int(header["item_count"])


# ---------------------------------------------------------------------------
# 写口：冻结（formal / shadow）、升正、签发
# ---------------------------------------------------------------------------

def _new_snapshot_no(track: str) -> str:
    tag = "FRM" if track == TRACK_FORMAL else "SHD"
    return f"ROS-{tag}-{now_iso().replace('-', '').replace(':', '').replace('+', '')[:14]}-{secrets.token_hex(3)}"


def _insert_ledger(conn: sqlite3.Connection, *, freeze_key: str, track: str, action: str,
                   result: str, snapshot_id: int | None, actor: str,
                   detail: dict | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO roster_freeze_ledger(ledger_no, freeze_key, track, action, result, snapshot_id,"
        " detail, actor, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (f"LED-{secrets.token_hex(8)}", freeze_key, track, action, result, snapshot_id,
         json.dumps(detail or {}, ensure_ascii=False), actor or "system", now_iso()),
    )
    return int(cur.lastrowid)


def _insert_snapshot(conn: sqlite3.Connection, *, track: str, freeze_key: str, scope: str,
                     report_no: str | None, age_no: str | None, sections: dict[str, list[dict]],
                     missing: list[dict], actor: str, note: str,
                     origin_snapshot_id: int | None = None, status: str | None = None) -> int:
    complete = not missing and all(sections.get(s) for s in SECTION_ORDER)
    item_count = sum(len(sections.get(s, [])) for s in SECTION_ORDER)
    content_hash = hash_package(sections)
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO roster_snapshot(snapshot_no, track, freeze_key, scope, report_no, age_no,"
        " status, complete, item_count, content_hash, missing, origin_snapshot_id, actor, note,"
        " created_at, frozen_at, promoted_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (_new_snapshot_no(track), track, freeze_key, scope, report_no, age_no,
         status or ("已冻结" if complete else "残缺"), 1 if complete else 0, item_count,
         content_hash, json.dumps(missing or [], ensure_ascii=False), origin_snapshot_id,
         actor or "system", note or "", ts, ts, ts if track == TRACK_FORMAL and origin_snapshot_id is None else None),
    )
    sid = int(cur.lastrowid)
    seq = 0
    for sec in SECTION_ORDER:
        key_col = SECTION_TABLE[sec][1]
        for row in sections.get(sec, []):
            seq += 1
            conn.execute(
                "INSERT INTO roster_snapshot_item(snapshot_id, section, row_key, source_id, seq, payload)"
                " VALUES (?,?,?,?,?,?)",
                (sid, sec, str(row.get(key_col) or ""), row.get("id"), seq, canonical_row(row)),
            )
    return sid


def freeze_roster(payload: dict[str, Any] | None = None, actor: str = "system") -> dict[str, Any]:
    """冻结一本整本名册。

    payload: track('formal'|'shadow')、report_no / age_no（锚点）、freeze_key（幂等键）、note。
    - formal 残册：抛 RosterIncompleteError，整事务回滚（甲路径）；
    - shadow 残册：照常落影子包但 complete=0 + missing 点名（乙路径留痕，灯判红）；
    - 同 (track, freeze_key) 并发/重复请求幂等返回同一本（双冻结不双册）。
    """
    data = dict(payload or {})
    track = str(data.get("track") or TRACK_FORMAL).strip()
    if track not in TRACKS:
        raise RosterError(f"未知名册轨道: {track}", code="ROSTER_BAD_TRACK")
    report_no = str(data.get("report_no") or "").strip() or None
    age_no = str(data.get("age_no") or "").strip() or None
    freeze_key = str(data.get("freeze_key") or "").strip() or None
    note = str(data.get("note") or "")

    conn = connect()
    conn.isolation_level = None  # 手动事务，配合 BEGIN IMMEDIATE 做并发串行
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("BEGIN IMMEDIATE")

        if report_no and not age_no:
            rep = conn.execute("SELECT age_no FROM report_issue WHERE report_no=?", (report_no,)).fetchone()
            if not rep:
                conn.rollback()
                raise RosterMissingError(f"报告不存在: {report_no}")
            age_no = rep["age_no"]
        if not age_no:
            conn.rollback()
            raise ValueError("冻结名册需要 report_no 或 age_no 作为锚点")
        if not freeze_key:
            freeze_key = f"report:{report_no}" if report_no else f"age:{age_no}"
        scope = "report" if report_no else "age"

        sections, missing = build_package(conn, age_no=age_no)
        complete = not missing and all(sections.get(s) for s in SECTION_ORDER)

        if track == TRACK_FORMAL and not complete:
            conn.rollback()
            raise RosterIncompleteError(
                f"正式名册残缺，冻结整笔回滚：{_missing_text(missing)}", missing=missing
            )

        existing = conn.execute(
            "SELECT * FROM roster_snapshot WHERE track=? AND freeze_key=?", (track, freeze_key)
        ).fetchone()
        if existing:
            _insert_ledger(conn, freeze_key=freeze_key, track=track, action="freeze",
                           result="existing", snapshot_id=existing["id"], actor=actor,
                           detail={"reason": "幂等命中既有名册，不另立册"})
            conn.commit()
            view = _snapshot_view(conn, existing)
            view["idempotent"] = True
            return view

        sid = _insert_snapshot(
            conn, track=track, freeze_key=freeze_key, scope=scope, report_no=report_no,
            age_no=age_no, sections=sections, missing=missing, actor=actor, note=note,
        )
        _insert_ledger(
            conn, freeze_key=freeze_key, track=track, action="freeze",
            result="complete" if complete else "incomplete", snapshot_id=sid, actor=actor,
            detail={"complete": complete, "missing": missing, "note": note},
        )
        conn.commit()
        header = conn.execute("SELECT * FROM roster_snapshot WHERE id=?", (sid,)).fetchone()
        view = _snapshot_view(conn, header)
        view["idempotent"] = False
        return view
    except RosterError:
        raise
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def promote_shadow(*, snapshot_id: int | None = None, freeze_key: str | None = None,
                   actor: str = "system") -> dict[str, Any]:
    """乙路径升正：把齐套影子包复制为正式名册集合（哈希/条目一致），影子包留档不动。"""
    conn = connect()
    conn.isolation_level = None
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("BEGIN IMMEDIATE")
        if snapshot_id is not None:
            shadow = conn.execute("SELECT * FROM roster_snapshot WHERE id=? AND track='shadow'",
                                  (snapshot_id,)).fetchone()
        elif freeze_key:
            shadow = conn.execute("SELECT * FROM roster_snapshot WHERE track='shadow' AND freeze_key=?",
                                  (freeze_key,)).fetchone()
        else:
            conn.rollback()
            raise ValueError("升正需要 snapshot_id 或 freeze_key")
        if not shadow:
            conn.rollback()
            raise RosterMissingError("未找到待升正的影子名册包")
        if int(shadow["complete"] or 0) != 1 or not _header_verified(conn, shadow):
            conn.rollback()
            raise RosterIncompleteError("残缺/哈希不符的影子名册不得升正",
                                        missing=json.loads(shadow["missing"] or "[]"))

        clash = conn.execute(
            "SELECT id FROM roster_snapshot WHERE track='formal' AND freeze_key=?",
            (shadow["freeze_key"],),
        ).fetchone()
        if clash:
            conn.rollback()
            raise RosterError(f"正式轨已存在同名名册 {shadow['freeze_key']}，禁止双册",
                              code="ROSTER_FORMAL_EXISTS")

        items = conn.execute(
            "SELECT section, row_key, source_id, seq, payload FROM roster_snapshot_item"
            " WHERE snapshot_id=? ORDER BY seq, id", (shadow["id"],)
        ).fetchall()
        ts = now_iso()
        cur = conn.execute(
            "INSERT INTO roster_snapshot(snapshot_no, track, freeze_key, scope, report_no, age_no,"
            " status, complete, item_count, content_hash, missing, origin_snapshot_id, actor, note,"
            " created_at, frozen_at, promoted_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_new_snapshot_no(TRACK_FORMAL), TRACK_FORMAL, shadow["freeze_key"], shadow["scope"],
             shadow["report_no"], shadow["age_no"], "已升正", 1, int(shadow["item_count"]),
             shadow["content_hash"], shadow["missing"], shadow["id"], actor or "system",
             f"升正自影子册 #{shadow['id']}", ts, shadow["frozen_at"], ts),
        )
        formal_id = int(cur.lastrowid)
        for it in items:
            conn.execute(
                "INSERT INTO roster_snapshot_item(snapshot_id, section, row_key, source_id, seq, payload)"
                " VALUES (?,?,?,?,?,?)",
                (formal_id, it["section"], it["row_key"], it["source_id"], it["seq"], it["payload"]),
            )
        _insert_ledger(conn, freeze_key=shadow["freeze_key"], track=TRACK_FORMAL, action="promote",
                       result="promoted", snapshot_id=formal_id, actor=actor,
                       detail={"origin_shadow_id": shadow["id"], "content_hash": shadow["content_hash"]})
        conn.commit()
        header = conn.execute("SELECT * FROM roster_snapshot WHERE id=?", (formal_id,)).fetchone()
        return _snapshot_view(conn, header)
    except RosterError:
        raise
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def issue_certificate(*, report_id: int | None = None, report_no: str | None = None,
                      actor: str = "system", freeze_key: str | None = None) -> dict[str, Any]:
    """甲路径签发写口：单事务内 校验/补写名册 → 挂签发键 → 报告翻已签发。

    - 已有有效绑定：幂等返回同一签发键（并发签发不产生第二条键）；
    - 已有齐套正式快照（先点过冻结）：校验哈希后挂键；
    - 没有快照：在本事务内从活表整链装配并写入只读名册（同事务写名册+挂键）；
      装配残缺 → ROLLBACK，报告状态/条数/键/名册全部不立（甲路径整笔回滚）。
    """
    conn = connect()
    conn.isolation_level = None
    try:
        conn.execute("PRAGMA busy_timeout=8000")
        conn.execute("BEGIN IMMEDIATE")

        rep_row = None
        if report_id is not None:
            rep_row = conn.execute("SELECT * FROM report_issue WHERE id=?", (report_id,)).fetchone()
        elif report_no:
            rep_row = conn.execute("SELECT * FROM report_issue WHERE report_no=?", (report_no,)).fetchone()
        else:
            conn.rollback()
            raise ValueError("签发需要 report_id 或 report_no")
        if not rep_row:
            conn.rollback()
            raise RosterMissingError(f"报告不存在: id={report_id} no={report_no}", code="REPORT_NOT_FOUND")
        report = dict(rep_row)
        rno = report["report_no"]
        fk = freeze_key or f"report:{rno}"
        ts = now_iso()

        existing_binding = conn.execute(
            "SELECT * FROM roster_issue_binding WHERE report_id=?", (report["id"],)
        ).fetchone()
        if existing_binding:
            b = dict(existing_binding)
            snap_row = conn.execute("SELECT * FROM roster_snapshot WHERE id=?", (b["snapshot_id"],)).fetchone()
            if not snap_row or int(snap_row["complete"] or 0) != 1 or not _header_verified(conn, snap_row):
                conn.rollback()
                raise RosterError("既有签发键指向的名册快照缺失/残缺/哈希不符，拒绝重复签发",
                                  code="ROSTER_SNAPSHOT_BROKEN")
            conn.commit()
            return {
                "report": dict(conn.execute("SELECT * FROM report_issue WHERE id=?", (report["id"],)).fetchone()),
                "binding": b,
                "snapshot": _snapshot_view(conn, snap_row),
                "seal_lit": True,
                "idempotent": True,
            }

        snap_row = conn.execute(
            "SELECT * FROM roster_snapshot WHERE track='formal' AND (freeze_key=? OR report_no=?)"
            " ORDER BY id DESC LIMIT 1", (fk, rno)
        ).fetchone()

        if snap_row is None:
            # 签发写口同事务写入只读名册（不是局部刷新：七段整链一次装配）。
            sections, missing = build_package(conn, age_no=str(report.get("age_no") or ""))
            complete = not missing and all(sections.get(s) for s in SECTION_ORDER)
            if not complete:
                conn.rollback()  # 未齐内容一并回滚：名册/键/状态都不立
                raise RosterIncompleteError(
                    f"缺名册快照且评定主链不齐，签发整笔回滚：{_missing_text(missing)}",
                    missing=missing,
                )
            sid = _insert_snapshot(
                conn, track=TRACK_FORMAL, freeze_key=fk, scope="report", report_no=rno,
                age_no=report.get("age_no"), sections=sections, missing=[], actor=actor,
                note="签发写口同事务冻结名册",
            )
            _insert_ledger(conn, freeze_key=fk, track=TRACK_FORMAL, action="freeze",
                           result="complete", snapshot_id=sid, actor=actor,
                           detail={"via": "issue_txn"})
            snap_row = conn.execute("SELECT * FROM roster_snapshot WHERE id=?", (sid,)).fetchone()
        else:
            if int(snap_row["complete"] or 0) != 1 or not _header_verified(conn, snap_row):
                conn.rollback()
                raise RosterIncompleteError("已冻结名册残缺或哈希不符，签发回滚")

        seal_key = f"SEAL-{rno}-{snap_row['snapshot_no']}"
        try:
            cur = conn.execute(
                "INSERT INTO roster_issue_binding(report_id, report_no, snapshot_id, freeze_key,"
                " seal_key, actor, created_at) VALUES (?,?,?,?,?,?,?)",
                (report["id"], rno, snap_row["id"], fk, seal_key, actor or "system", ts),
            )
            binding_id = int(cur.lastrowid)
        except sqlite3.IntegrityError as e:
            conn.rollback()
            raise RosterError(f"签发键冲突，签发不立: {e}", code="SEAL_KEY_CONFLICT") from e

        conn.execute(
            "UPDATE report_issue SET status=?, updated_at=? WHERE id=?",
            (ISSUED_STATUS, ts, report["id"]),
        )
        _insert_ledger(conn, freeze_key=fk, track=TRACK_FORMAL, action="issue", result="issued",
                       snapshot_id=snap_row["id"], actor=actor,
                       detail={"binding_id": binding_id, "seal_key": seal_key})
        conn.commit()

        audit("report_issue", report["id"], "issue",
              f"名册签发 {seal_key} -> snapshot#{snap_row['id']}({snap_row['snapshot_no']})", actor)

        return {
            "report": dict(conn.execute("SELECT * FROM report_issue WHERE id=?", (report["id"],)).fetchone()),
            "binding": dict(conn.execute("SELECT * FROM roster_issue_binding WHERE id=?", (binding_id,)).fetchone()),
            "snapshot": _snapshot_view(conn, snap_row),
            "seal_lit": True,
            "idempotent": False,
        }
    except RosterError:
        raise
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 读口：灯态 / 附页 / 名册集合（四模块共用的唯一裁判）
# ---------------------------------------------------------------------------

def seal_state(*, report_no: str | None = None, report_id: int | None = None,
               freeze_key: str | None = None) -> dict[str, Any]:
    """签章/出证灯的唯一裁判：只认完整且哈希自洽的正式名册 + 有效签发绑定。"""
    with connect() as conn:
        report = None
        if report_id is not None:
            r = conn.execute("SELECT * FROM report_issue WHERE id=?", (report_id,)).fetchone()
            report = dict(r) if r else None
        elif report_no:
            r = conn.execute("SELECT * FROM report_issue WHERE report_no=?", (report_no,)).fetchone()
            report = dict(r) if r else None

        binding = None
        if report:
            b = conn.execute("SELECT * FROM roster_issue_binding WHERE report_id=? ORDER BY id DESC LIMIT 1",
                             (report["id"],)).fetchone()
            binding = dict(b) if b else None
        elif freeze_key:
            b = conn.execute("SELECT * FROM roster_issue_binding WHERE freeze_key=? ORDER BY id DESC LIMIT 1",
                             (freeze_key,)).fetchone()
            binding = dict(b) if b else None

        if binding:
            snap_row = conn.execute("SELECT * FROM roster_snapshot WHERE id=?",
                                    (binding["snapshot_id"],)).fetchone()
            if snap_row and int(snap_row["complete"] or 0) == 1 and _header_verified(conn, snap_row):
                view = _snapshot_view(conn, snap_row)
                return {
                    "lit": True, "ready": True, "state": "issued", "code": "OK",
                    "reason": "已按齐套名册快照出证并挂签发键",
                    "report_no": binding["report_no"], "snapshot_id": snap_row["id"],
                    "snapshot_no": snap_row["snapshot_no"], "track": snap_row["track"],
                    "seal_key": binding["seal_key"], "binding_id": binding["id"],
                    "snapshot": view,
                }
            return {
                "lit": False, "ready": False, "state": "broken_binding",
                "code": "ROSTER_SNAPSHOT_BROKEN",
                "reason": "签发键已挂，但指向的名册快照缺失/残缺/哈希不符 —— 半修不得亮灯",
                "report_no": binding["report_no"], "snapshot_id": binding["snapshot_id"],
                "seal_key": binding["seal_key"], "binding_id": binding["id"],
            }

        fk = freeze_key or (f"report:{report['report_no']}" if report else None)
        snap_row = None
        if fk:
            snap_row = conn.execute(
                "SELECT * FROM roster_snapshot WHERE track='formal' AND freeze_key=? ORDER BY id DESC LIMIT 1",
                (fk,)).fetchone()
        if snap_row is None and report:
            snap_row = conn.execute(
                "SELECT * FROM roster_snapshot WHERE track='formal' AND report_no=? ORDER BY id DESC LIMIT 1",
                (report["report_no"],)).fetchone()

        if snap_row and int(snap_row["complete"] or 0) == 1 and _header_verified(conn, snap_row):
            return {
                "lit": False, "ready": True, "state": "frozen", "code": "ROSTER_READY",
                "reason": "整本名册已冻结且校验自洽，可签发；签章尚未盖",
                "report_no": report["report_no"] if report else report_no,
                "snapshot_id": snap_row["id"], "snapshot_no": snap_row["snapshot_no"],
                "track": TRACK_FORMAL, "content_hash": snap_row["content_hash"],
            }
        if snap_row:
            return {
                "lit": False, "ready": False, "state": "incomplete",
                "code": "ROSTER_INCOMPLETE",
                "reason": "正式名册残缺，不得齐套亮灯",
                "report_no": report["report_no"] if report else report_no,
                "snapshot_id": snap_row["id"], "missing": json.loads(snap_row["missing"] or "[]"),
            }
        return {
            "lit": False, "ready": False, "state": "missing",
            "code": "ROSTER_SNAPSHOT_MISSING",
            "reason": "缺名册快照：请先冻结整本名册；活表行数不能替代快照",
            "report_no": report["report_no"] if report else report_no,
            "freeze_key": fk,
        }


def roster_appendix(*, report_no: str | None = None, age_no: str | None = None,
                    freeze_key: str | None = None, track: str = TRACK_FORMAL) -> dict[str, Any]:
    """名册附页：返回冻结名册集合；无册时显式 exists=False / items=[]（同缺口径）。"""
    snap = find_snapshot(freeze_key, track, report_no=report_no)
    if not snap:
        return {
            "exists": False, "complete": False, "track": track,
            "report_no": report_no, "age_no": age_no, "freeze_key": freeze_key,
            "snapshot_id": None, "snapshot_no": None,
            "sections": {}, "items": [], "missing": [{"reason": "名册快照未落"}],
            "content_hash": None,
        }
    return {
        "exists": True, "complete": bool(snap["complete"] == 1), "track": snap["track"],
        "report_no": snap.get("report_no"), "age_no": snap.get("age_no"),
        "freeze_key": snap["freeze_key"], "snapshot_id": snap["id"],
        "snapshot_no": snap["snapshot_no"], "content_hash": snap["content_hash"],
        "frozen_at": snap.get("frozen_at"), "status": snap.get("status"),
        "sections": snap["sections"], "items": snap["items"], "missing": snap["missing"],
    }


def section_rows(section: str, *, report_no: str | None = None, age_no: str | None = None,
                 freeze_key: str | None = None, track: str = TRACK_FORMAL) -> list[dict[str, Any]]:
    """出证口径读名册某一段：只读快照副本；无齐套正式册则返回 []（绝不回退活表）。"""
    if section not in SECTION_ORDER:
        raise ValueError(f"未知名册段: {section}")
    appx = roster_appendix(report_no=report_no, age_no=age_no, freeze_key=freeze_key, track=track)
    if not appx["exists"] or not appx["complete"]:
        return []
    return list(appx["sections"].get(section, []))


def list_snapshots(limit: int = 200, track: str | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if track:
            rows = conn.execute(
                "SELECT * FROM roster_snapshot WHERE track=? ORDER BY id DESC LIMIT ?", (track, limit)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM roster_snapshot ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# 账实对账：旁路账册 ↔ 名册包 ↔ 签发键 双写联查；快照 vs 活表漂移
# ---------------------------------------------------------------------------

def reconcile(include_live_drift: bool = True) -> dict[str, Any]:
    report: dict[str, Any] = {"generated_at": now_iso(), "integrity_ok": True,
                              "snapshots": [], "ledger": {}, "bindings": {}, "live_drift": []}
    with connect() as conn:
        snaps = conn.execute("SELECT * FROM roster_snapshot ORDER BY id").fetchall()
        for s in snaps:
            ver = _header_verified(conn, s)
            item_n = conn.execute("SELECT COUNT(*) AS c FROM roster_snapshot_item WHERE snapshot_id=?",
                                  (s["id"],)).fetchone()["c"]
            ledger_n = conn.execute("SELECT COUNT(*) AS c FROM roster_freeze_ledger WHERE snapshot_id=?",
                                    (s["id"],)).fetchone()["c"]
            binding_n = conn.execute("SELECT COUNT(*) AS c FROM roster_issue_binding WHERE snapshot_id=?",
                                     (s["id"],)).fetchone()["c"]
            ok = ver and item_n == int(s["item_count"])
            if not ok:
                report["integrity_ok"] = False
            report["snapshots"].append({
                "snapshot_id": s["id"], "snapshot_no": s["snapshot_no"], "track": s["track"],
                "freeze_key": s["freeze_key"], "report_no": s["report_no"],
                "complete": int(s["complete"]), "item_count": int(s["item_count"]),
                "actual_item_count": item_n, "hash_ok": ver,
                "ledger_refs": ledger_n, "binding_refs": binding_n, "ok": ok,
            })

        ledgers = conn.execute("SELECT * FROM roster_freeze_ledger ORDER BY id").fetchall()
        report["ledger"] = {"count": len(ledgers),
                           "by_action": _count_by(ledgers, "action"),
                           "by_result": _count_by(ledgers, "result")}
        snap_ids = {s["id"] for s in snaps}
        for l in ledgers:
            if l["snapshot_id"] is not None and l["snapshot_id"] not in snap_ids:
                report["integrity_ok"] = False
                report.setdefault("orphan_ledger", []).append(dict(l))

        bindings = conn.execute("SELECT * FROM roster_issue_binding ORDER BY id").fetchall()
        report["bindings"] = {"count": len(bindings)}
        seal_keys = [b["seal_key"] for b in bindings]
        if len(seal_keys) != len(set(seal_keys)):
            report["integrity_ok"] = False
        report_ids = [b["report_id"] for b in bindings]
        if len(report_ids) != len(set(report_ids)):
            report["integrity_ok"] = False
        for b in bindings:
            s = conn.execute("SELECT * FROM roster_snapshot WHERE id=?", (b["snapshot_id"],)).fetchone()
            if not s or int(s["complete"] or 0) != 1 or not _header_verified(conn, s):
                report["integrity_ok"] = False
                report.setdefault("bad_bindings", []).append(dict(b))
            rep = conn.execute("SELECT status FROM report_issue WHERE id=?", (b["report_id"],)).fetchone()
            if not rep or rep["status"] != ISSUED_STATUS:
                report["integrity_ok"] = False
                report.setdefault("binding_status_mismatch", []).append(dict(b))

        if include_live_drift:
            for s in snaps:
                if s["track"] != TRACK_FORMAL or int(s["complete"] or 0) != 1:
                    continue
                items = conn.execute(
                    "SELECT section, row_key, payload FROM roster_snapshot_item WHERE snapshot_id=?"
                    " ORDER BY seq, id", (s["id"],)
                ).fetchall()
                for it in items:
                    sec = it["section"]
                    table, key_col = SECTION_TABLE[sec]
                    live = conn.execute(f"SELECT * FROM {table} WHERE {key_col}=? ORDER BY id LIMIT 1",
                                       (it["row_key"],)).fetchone()
                    frozen = json.loads(it["payload"])
                    if not live:
                        report["live_drift"].append({"snapshot_id": s["id"], "section": sec,
                                                     "row_key": it["row_key"], "drifted": True,
                                                     "reason": "活表行已不存在"})
                        continue
                    live_d = dict(live)
                    changed = {k: {"frozen": frozen.get(k), "live": live_d.get(k)}
                              for k in set(frozen) | set(live_d)
                              if k not in {"created_at", "updated_at"} and frozen.get(k) != live_d.get(k)}
                    entry: dict[str, Any] = {
                        "snapshot_id": s["id"], "section": sec, "row_key": it["row_key"],
                        "drifted": bool(changed), "changed_fields": sorted(changed.keys()),
                        "frozen": frozen, "live": live_d,
                    }
                    if sec == "grades":
                        entry.update({"frozen_mpa": frozen.get("mpa"), "live_mpa": live_d.get("mpa")})
                    if sec == "ages":
                        entry.update({"frozen_days": frozen.get("days"), "live_days": live_d.get("days")})
                    report["live_drift"].append(entry)
    return report


def _count_by(rows, col: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rows:
        k = str(r[col] or "?")
        out[k] = out.get(k, 0) + 1
    return out


def page_bundle() -> dict[str, Any]:
    return {
        "service": "roster_svc.py",
        "title": "评定名册快照",
        "tables": ["roster_snapshot", "roster_snapshot_item", "roster_issue_binding", "roster_freeze_ledger"],
        "note": "出证前冻结整本名册；正式/影子双轨；只读快照与活表分轨；双冻结不双册。",
    }
