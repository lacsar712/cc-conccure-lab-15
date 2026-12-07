# -*- coding: utf-8 -*-
"""Framework-agnostic handlers; adapters translate Request/Response."""
from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
import os

from auth import ensure_users, login, user_of
from db import ensure_db
from seed import seed_data
from session_util import COOKIE, TOKEN_HDR, current_user, require_login, require_write
from services.policy import policy_bundle
from services import GATE_MOD

FRONTEND = Path(os.environ.get("LAB_FRONTEND") or str(Path(__file__).resolve().parents[1] / "frontend"))


def boot() -> None:
    ensure_users()
    ensure_db()
    seed_data()


def json_bytes(data, status: int = 200):
    return status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"


def html_bytes(name: str):
    path = FRONTEND / name
    if not path.is_file():
        return 404, b"not found", "text/plain"
    return 200, path.read_text(encoding="utf-8").encode("utf-8"), "text/html; charset=utf-8"


def static_bytes(rel: str):
    base = FRONTEND.resolve()
    fp = (FRONTEND / rel).resolve()
    if not str(fp).startswith(str(base)) or not fp.is_file():
        return 404, b"not found", "text/plain"
    ctype = "application/octet-stream"
    if fp.suffix == ".css":
        ctype = "text/css; charset=utf-8"
    elif fp.suffix == ".js":
        ctype = "application/javascript; charset=utf-8"
    return 200, fp.read_bytes(), ctype


def handle(method: str, path: str, body: dict | None, cookies: dict, headers: dict, path_params: dict | None = None):
    """Return (status, body_bytes, content_type, set_cookie|None, del_cookie|None, redirect|None)."""
    class R:
        pass
    req = R()
    req.cookies = cookies or {}
    req.headers = headers or {}
    req.json_body = body or {}
    req.query = {}
    if "?" in path:
        path, qs = path.split("?", 1)
        for part in qs.split("&"):
            if "=" in part:
                k, v = part.split("=", 1)
                req.query[k] = v

    path_params = path_params or {}

    def _user():
        return current_user(req)

    if method == "GET" and path == "/login":
        st, b, ct = html_bytes("login.html")
        return st, b, ct, None, None, None
    if method == "GET" and path in ("/", ""):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        # first page
        from services import FIRST_PAGE
        st, b, ct = html_bytes(f"{FIRST_PAGE}.html")
        return st, b, ct, None, None, None
    if method == "GET" and path.endswith(".html"):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        st, b, ct = html_bytes(path.lstrip("/"))
        return st, b, ct, None, None, None
    if method == "GET" and path.startswith("/static/"):
        st, b, ct = static_bytes(path[len("/static/"):])
        return st, b, ct, None, None, None

    if method == "POST" and path == "/api/login":
        token = login(str((body or {}).get("username") or ""), str((body or {}).get("password") or ""))
        if not token:
            return json_bytes({"error": "用户名或密码错误"}, 401) + (None, None, None)
        st, b, ct = json_bytes({"ok": True, "user": user_of(token), "token": token})
        return st, b, ct, (COOKIE, token), None, None
    if method == "POST" and path == "/api/logout":
        st, b, ct = json_bytes({"ok": True})
        return st, b, ct, None, COOKIE, None
    if method == "GET" and path == "/api/me":
        try:
            u = require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"user": u}) + (None, None, None)
    if method == "GET" and path == "/api/policy":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(policy_bundle()) + (None, None, None)

    gate = import_module(f"services.{GATE_MOD}")
    if method == "GET" and path.startswith("/api/gate/snapshot"):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.snapshot(req.query.get("ref") or req.query.get("batch_no") or "")) + (None, None, None)
    if method == "GET" and path == "/api/gate/triage":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.triage()) + (None, None, None)
    if method == "GET" and path == "/api/gate/board":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.board()) + (None, None, None)

    # ===== conccure-15 评定名册快照 / 签发键 / 四模块灯态 =====
    from services import roster_svc
    from services import reports_svc as _reports_svc
    from services import grades_svc as _grades_svc
    from services import ages_svc as _ages_svc

    def _roster_error_resp(e: Exception):
        if isinstance(e, roster_svc.RosterIncompleteError):
            return json_bytes({"error": str(e), "code": e.code, "missing": e.missing}, 409) + (None, None, None)
        if isinstance(e, roster_svc.RosterMissingError):
            return json_bytes({"error": str(e), "code": e.code}, 409) + (None, None, None)
        if isinstance(e, roster_svc.RosterError):
            return json_bytes({"error": str(e), "code": getattr(e, "code", "ROSTER_ERROR")}, 400) + (None, None, None)
        return json_bytes({"error": str(e)}, 400) + (None, None, None)

    if method == "POST" and path == "/api/roster/freeze":
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        try:
            snap = roster_svc.freeze_roster(body or {}, u["username"])
        except Exception as e:  # noqa: BLE001 — 统一映射为 JSON 错误
            return _roster_error_resp(e)
        return json_bytes({"ok": True, "snapshot": snap, "seal_ready": bool(snap.get("complete"))}) + (None, None, None)

    if method == "POST" and path == "/api/roster/promote":
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        try:
            snap = roster_svc.promote_shadow(
                snapshot_id=(body or {}).get("snapshot_id"),
                freeze_key=(body or {}).get("freeze_key"),
                actor=u["username"],
            )
        except Exception as e:  # noqa: BLE001
            return _roster_error_resp(e)
        return json_bytes({"ok": True, "snapshot": snap}) + (None, None, None)

    if method == "POST" and path == "/api/reports/issue":
        try:
            u = require_write(req)
        except PermissionError as e:
            return json_bytes({"error": str(e)}, 403) + (None, None, None)
        try:
            out = _reports_svc.issue_report(body or {}, u["username"])
        except Exception as e:  # noqa: BLE001
            return _roster_error_resp(e)
        return json_bytes({"ok": True, **out}) + (None, None, None)

    if method == "GET" and path == "/api/roster/seal-state":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        q = req.query
        return json_bytes(roster_svc.seal_state(
            report_no=q.get("report_no") or None,
            report_id=int(q["report_id"]) if q.get("report_id") else None,
            freeze_key=q.get("freeze_key") or None,
        )) + (None, None, None)

    if method == "GET" and path == "/api/roster/appendix":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        q = req.query
        return json_bytes(roster_svc.roster_appendix(
            report_no=q.get("report_no") or None,
            age_no=q.get("age_no") or None,
            freeze_key=q.get("freeze_key") or None,
            track=q.get("track") or roster_svc.TRACK_FORMAL,
        )) + (None, None, None)

    if method == "GET" and path == "/api/roster/snapshots":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        q = req.query
        return json_bytes({"items": roster_svc.list_snapshots(
            limit=int(q.get("limit") or 200), track=q.get("track") or None)}) + (None, None, None)

    if method == "GET" and path == "/api/roster/reconcile":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(roster_svc.reconcile()) + (None, None, None)

    if method == "GET" and path == "/api/gate/roster":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.roster_gate(req.query.get("ref") or "")) + (None, None, None)

    if method == "GET" and path == "/api/reports/roster-board":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(_reports_svc.roster_board()) + (None, None, None)

    if method == "GET" and path == "/api/grades/issuance-light":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        q = req.query
        return json_bytes(_grades_svc.issuance_light(
            report_no=q.get("report_no") or None,
            freeze_key=q.get("freeze_key") or None,
            ref=q.get("ref") or None,
        )) + (None, None, None)

    if method == "GET" and path == "/api/ages/roster-view":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        q = req.query
        return json_bytes(_ages_svc.roster_age_view(
            report_no=q.get("report_no") or None,
            freeze_key=q.get("freeze_key") or None,
            ref=q.get("ref") or None,
        )) + (None, None, None)

    from services import API_MAP
    for slug, modname in API_MAP.items():
        base = f"/api/{slug}"
        if path == base and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes({"items": svc.list_items()}) + (None, None, None)
        if path == base + "/summary" and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module(f"services.{modname}")
            return json_bytes(svc.summarize()) + (None, None, None)
        if path == base and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.create_item(body or {}, u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)
        if path.startswith(base + "/") and path.endswith("/status") and method == "POST":
            try:
                u = require_write(req)
            except PermissionError as e:
                return json_bytes({"error": str(e)}, 403) + (None, None, None)
            parts = path.strip("/").split("/")
            # api/{slug}/{id}/status
            try:
                item_id = int(parts[2])
            except Exception:
                return json_bytes({"error": "bad id"}, 400) + (None, None, None)
            svc = import_module(f"services.{modname}")
            try:
                item = svc.update_status(item_id, str((body or {}).get("status") or ""), u["username"])
            except ValueError as e:
                return json_bytes({"error": str(e)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)

    return 404, b"not found", "text/plain", None, None, None
