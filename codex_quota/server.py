"""Threaded HTTP snapshot ingestion and presentation."""

from __future__ import annotations

from datetime import date
from functools import partial
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
from threading import Lock
import time
from urllib.parse import parse_qs, quote, unquote, urlsplit

from .aggregator import (
    _active_window, _iso, _latest_per_device, aggregate_snapshots, archive_snapshot,
    load_snapshots_from_dir, write_snapshot_file,
)


_MAX_BODY = 2 * 1024 * 1024
_MAX_CONFIG_BODY = 256 * 1024
_DEVICE_ROUTE = "/api/devices/"
_DEVICE_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,127}")
_WEEK = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_LOGIN_HTML = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Codex 成员周额度监控 · 团队口令验证</title>
<main><h1>Codex 成员周额度监控</h1><!-- ERROR -->
<form method="post" action="/api/login"><label for="token">团队口令</label>
<input id="token" name="token" type="password" autocomplete="current-password" required>
<button type="submit">进入实时看板</button></form></main></html>
"""


class _RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _sanitize_device_id(name):
    try:
        from .collector import sanitize_device_id
    except ModuleNotFoundError as error:
        if error.name != f"{__package__}.collector":
            raise
        return re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_")[:100] or "device"
    return sanitize_device_id(name)


def _reject_json_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def _valid_week(week):
    if not isinstance(week, str) or not _WEEK.fullmatch(week):
        return False
    try:
        date.fromisoformat(week)
    except ValueError:
        return False
    return True


def _valid_limit(value, incoming):
    return type(value) in (int, float) and 0 < value <= 100 and (not incoming or value >= 1)


def _normalize_config(value, default_limit, *, incoming=False):
    if not isinstance(value, dict):
        raise ValueError("config must be an object")
    rules = value.get("members") if incoming else value.get("members", {})
    if not isinstance(rules, dict):
        raise ValueError("members must be an object")
    limit = value.get("default_limit_percent", default_limit)
    if not _valid_limit(limit, incoming and "default_limit_percent" in value):
        raise ValueError("invalid default_limit_percent")
    members = {}
    for device_id, rule in rules.items():
        if not device_id.strip() or not isinstance(rule, dict):
            raise ValueError("each device must have a member rule object")
        normalized = {}
        for field in ("display_name", "group_as"):
            if field not in rule:
                continue
            if not isinstance(rule[field], str):
                raise ValueError(f"{field} must be a string")
            if label := rule[field].strip():
                normalized[field] = label
        if rule.get("limit_percent") is not None:
            if not _valid_limit(rule["limit_percent"], incoming):
                raise ValueError("invalid limit_percent")
            normalized["limit_percent"] = rule["limit_percent"]
        if normalized:
            members[device_id] = normalized
    return {"default_limit_percent": limit, "members": members}


class _SnapshotHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, data_dir, config_path, token, aggregate_options, save_lock, **kwargs):
        self.data_dir = data_dir
        self.config_path = config_path
        self.token = token
        self.aggregate_options = aggregate_options
        self.save_lock = save_lock
        super().__init__(*args, **kwargs)

    def _respond(self, status, body, content_type, *, cors=False, **headers):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, payload, **headers):
        body = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("utf-8")
        self._respond(status, body, "application/json; charset=utf-8", cors=True, **headers)

    def _html(self, status, body):
        self._respond(status, body.encode("utf-8"), "text/html; charset=utf-8")

    def _unauthorized(self):
        self._json(401, {"error": "unauthorized"}, **{"WWW-Authenticate": "Bearer"})

    def _matches_token(self, candidate):
        return isinstance(candidate, str) and hmac.compare_digest(
            candidate.encode("utf-8", errors="surrogatepass"), self.token.encode("utf-8", errors="surrogatepass")
        )

    def log_request(self, code="-", size="-"):
        path = getattr(self, "path", "").partition("?")[0]
        self.log_message('"%s %s %s" %s %s', self.command, path, self.request_version, code, size)

    def _cookie_token(self):
        for pair in self.headers.get("Cookie", "").split(";"):
            name, _, value = pair.lstrip().partition("=")
            if name == "cqm_token":
                try:
                    if not re.search(r"%(?![0-9a-fA-F]{2})", value):
                        return unquote(value, errors="strict")
                except UnicodeError:
                    return None
                return None
        return None

    def _authorized(self, query, *, bearer_only=False):
        if not self.token:
            return True
        header = self.headers.get("Authorization", "")
        if header.startswith("Bearer ") and self._matches_token(header[7:]):
            return True
        if bearer_only:
            return False
        return self._matches_token(query.get("token")) or self._matches_token(self._cookie_token())

    def _read_body(self, limit, too_large):
        try:
            length = int(self.headers.get("Content-Length", ""))
            if length <= 0:
                raise ValueError
        except ValueError:
            raise _RequestError(400, "invalid Content-Length") from None
        if length > limit:
            raise _RequestError(413, too_large)
        payload = self.rfile.read(length)
        if len(payload) != length:
            raise _RequestError(400, "incomplete request body")
        return payload

    def _read_json(self, limit=_MAX_CONFIG_BODY, too_large="request body exceeds 256 KiB", invalid="invalid JSON body"):
        payload = self._read_body(limit, too_large)
        try:
            return json.loads(payload, parse_constant=_reject_json_constant)
        except (ValueError, RecursionError):
            raise _RequestError(400, invalid) from None

    def _load_config(self):
        try:
            try:
                text = self.config_path.read_text(encoding="utf-8")
            except FileNotFoundError:
                text = "{}"
            return _normalize_config(json.loads(text, parse_constant=_reject_json_constant),
                                     self.aggregate_options["member_limit_percent"])
        except (ValueError, RecursionError):
            raise _RequestError(503, "invalid members configuration; check the members JSON file") from None

    def _aggregate(self, snapshots, config):
        return aggregate_snapshots(snapshots, members_config=config, **self.aggregate_options)

    def _summary(self):
        with self.save_lock:
            snapshots = load_snapshots_from_dir(self.data_dir)
            config = self._load_config()
        return self._aggregate(snapshots, config)

    def _redirect_home(self, cookie=None):
        headers = {"Location": "/"}
        if cookie is not None:
            headers["Set-Cookie"] = cookie
        self._respond(302, b"", "text/plain; charset=utf-8", **headers)

    def _auth_cookie(self):
        return f"cqm_token={quote(self.token, safe='')}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"

    def _login(self):
        form = self.headers.get_content_type() == "application/x-www-form-urlencoded"
        if form:
            payload = self._read_body(16 * 1024, "login body exceeds 16 KiB")
            candidate = parse_qs(payload.decode("utf-8", errors="replace"), keep_blank_values=True).get("token", [None])[0]
        else:
            payload = self._read_json(16 * 1024, "login body exceeds 16 KiB", "invalid login payload")
            candidate = payload.get("token") if isinstance(payload, dict) else None
        if self.token and not self._matches_token(candidate):
            if form:
                return self._html(401, _LOGIN_HTML.replace("<!-- ERROR -->", '<p role="alert">口令不正确，请重试。</p>'))
            return self._unauthorized()
        cookie = self._auth_cookie() if self.token else None
        if form:
            return self._redirect_home(cookie)
        self._json(200, {"ok": True}, **({"Set-Cookie": cookie} if cookie else {}))

    def _page(self, path, query):
        if self.token:
            if self._matches_token(query.get("token")):
                return self._redirect_home(self._auth_cookie())
            if not self._authorized(query):
                return self._html(200, _LOGIN_HTML)
        summary = self._summary()
        try:
            if path == "/intro":
                from .intro import render_intro_html

                html = render_intro_html(sample_summary=summary)
            else:
                from .dashboard import render_dashboard_html

                html = render_dashboard_html(summary=summary, api_url="/api/summary")
        except ModuleNotFoundError as error:
            module = "intro" if path == "/intro" else "dashboard"
            if error.name != f"{__package__}.{module}":
                raise
            return self._json(200, summary)
        self._html(200, html)

    def _archive(self, query):
        root = self.data_dir / "history"
        week = query.get("week")
        if week is None:
            weeks = []
            if root.is_dir():
                for path in root.iterdir():
                    if (_valid_week(path.name) and path.is_dir() and not path.is_symlink()
                            and any(item.is_file() for item in path.glob("device_*.json"))):
                        weeks.append(path.name)
            return self._json(200, {"weeks": sorted(weeks, reverse=True)})
        if not _valid_week(week):
            raise _RequestError(400, "week must be a valid YYYY-MM-DD date")
        path = root / week
        with self.save_lock:
            snapshots = [] if path.is_symlink() else load_snapshots_from_dir(path)
            if not snapshots:
                raise _RequestError(404, "week not found")
            config = self._load_config()
        summary = self._aggregate(snapshots, config)
        self._json(200, {**summary, "history_week": week})

    def _members_config(self):
        if self.command != "GET":
            payload = self._read_json()
            try:
                config = _normalize_config(payload, self.aggregate_options["member_limit_percent"], incoming=True)
            except ValueError as error:
                raise _RequestError(400, str(error)) from None
            with self.save_lock:
                summary = self._aggregate(load_snapshots_from_dir(self.data_dir), config)
                write_snapshot_file(config, self.config_path)
            return self._json(200, {"ok": True, "config": config, "summary": summary})
        with self.save_lock:
            snapshots = _latest_per_device(load_snapshots_from_dir(self.data_dir))
            config = self._load_config()
        members = config["members"]
        ungrouped = {device_id: {key: value for key, value in rule.items() if key != "group_as"}
                     for device_id, rule in members.items()}
        raw = {snapshot["device"]["id"]: snapshot["device"].get("display_name") for snapshot in snapshots}
        data = self._aggregate(snapshots, {**config, "members": ungrouped})
        devices = []
        for row in data["devices"]:
            device_id = row["id"]
            name = raw[device_id]
            rule = members.get(device_id, {})
            devices.append({
                **{field: row[field] for field in (
                    "id", "os", "arch", "last_seen_iso", "quota_points_used",
                    "member_limit_percent", "limit_status",
                )},
                "raw_display_name": name if isinstance(name, str) and name else device_id,
                "display_name": row["member_name"],
                "configured_display_name": rule.get("display_name", ""),
                "configured_limit_percent": rule.get("limit_percent"),
                "configured_group_as": rule.get("group_as", ""),
            })
        self._json(200, {"editable": True, "config": config, "devices": devices})

    def _delete_device(self, path, query):
        payload = {}
        if self.command == "POST":
            payload = self._read_json()
            payload = payload if isinstance(payload, dict) else {}
            device_id = payload.get("device_id")
        else:
            try:
                device_id = unquote(path[len(_DEVICE_ROUTE):], errors="strict")
            except UnicodeError:
                raise _RequestError(400, "invalid device_id") from None
        if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
            raise _RequestError(400, "invalid device_id")

        def flag(name):
            return query.get(name) == "1" or payload.get(name) is True

        filename = f"device_{device_id}.json"
        with self.save_lock:
            snapshots = load_snapshots_from_dir(self.data_dir)
            config = self._load_config()
            remaining = [item for item in snapshots if item["device"]["id"] != device_id]
            # Once the live device is gone, retrying must not remove an older archive.
            if flag("include_current_history") and len(remaining) < len(snapshots):
                window, _, _ = _active_window(_latest_per_device(snapshots), time.time())
                reset = window["resets_at_iso"]
                week = reset[:10] if isinstance(reset, str) else None
                if not _valid_week(week):
                    epoch = window["resets_at"] if window["resets_at"] is not None else window["end_epoch"]
                    timestamp = _iso(epoch)
                    week = timestamp[:10] if timestamp else None
                if _valid_week(week):
                    directory = self.data_dir / "history" / week
                    if not directory.is_symlink():
                        (directory / filename).unlink(missing_ok=True)
            if flag("prune_config") and device_id in config["members"]:
                del config["members"][device_id]
                write_snapshot_file(config, self.config_path)
            (self.data_dir / filename).unlink(missing_ok=True)
            summary = self._aggregate(remaining, config)
        self._json(200, {"ok": True, "deleted": device_id, "summary": summary})

    def _snapshot(self):
        invalid = "invalid snapshot JSON or missing device.id or totals"
        snapshot = self._read_json(_MAX_BODY, "snapshot exceeds 2 MiB", invalid)
        device = snapshot.get("device") if isinstance(snapshot, dict) else None
        device_id = device.get("id") if isinstance(device, dict) else None
        if not isinstance(device_id, str) or not device_id.strip() or not isinstance(snapshot.get("totals"), dict):
            raise _RequestError(400, invalid)
        device_id = _sanitize_device_id(device_id)
        snapshot["device"]["id"] = device_id
        filename = f"device_{device_id}.json"
        try:
            with self.save_lock:
                archive_snapshot(snapshot, self.data_dir)
                write_snapshot_file(snapshot, self.data_dir / filename)
        except (ValueError, RecursionError):
            raise _RequestError(400, invalid) from None
        except OSError:
            self._json(500, {"error": "could not save snapshot"})
            return
        self._json(200, {"ok": True, "device_id": device_id, "saved": filename})

    def _dispatch(self):
        url = urlsplit(self.path)
        path = url.path
        method = self.command
        query = {name: values[0] for name, values in parse_qs(url.query, keep_blank_values=True).items()}
        if method == "GET" and path == "/api/health":
            return self._json(200, {"status": "ok"})
        if method == "GET" and path in ("/", "/dashboard", "/intro"):
            return self._page(path, query)
        if method == "POST" and path == "/api/login":
            return self._login()
        if method == "OPTIONS" and path.startswith("/api/"):
            return self._respond(204, b"", "text/plain; charset=utf-8", cors=True)
        snapshot = method == "POST" and path == "/api/snapshot"
        members = path == "/api/members-config" and method in ("GET", "PUT", "POST")
        device_delete = (method == "DELETE" and path.startswith(_DEVICE_ROUTE)) or (
            method == "POST" and path == "/api/devices/delete")
        read = method == "GET" and path in ("/api/summary", "/api/devices", "/api/history")
        if not (snapshot or members or device_delete or read):
            raise _RequestError(404, "not found")
        if not self._authorized(query, bearer_only=snapshot):
            return self._unauthorized()
        if snapshot:
            return self._snapshot()
        if members:
            return self._members_config()
        if device_delete:
            return self._delete_device(path, query)
        if path == "/api/history":
            return self._archive(query)
        summary = self._summary()
        if path == "/api/devices":
            summary = {"devices": summary["devices"], "generated_at": summary["generated_at"]}
        self._json(200, summary)

    def _handle(self):
        try:
            self._dispatch()
        except _RequestError as error:
            self._json(error.status, {"error": str(error)})
        except OSError:
            self._json(503, {"error": "could not read or update quota data"})

    do_GET = do_POST = do_PUT = do_DELETE = do_OPTIONS = _handle


class _IPv6HTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def create_server(
    host: str, port: int, data_dir: str | Path, token: str | None = None,
    usd_per_percent: float | None = None, warn_threshold: float = 80.0, crit_threshold: float = 90.0,
    member_limit_percent: float = 25.0, members_config_path: str | Path | None = None,
) -> ThreadingHTTPServer:
    directory = Path(data_dir).expanduser().resolve()
    config_path = Path(members_config_path).expanduser() if members_config_path is not None else directory / "members.json"
    directory.mkdir(parents=True, exist_ok=True)
    handler = partial(_SnapshotHandler, data_dir=directory, config_path=config_path, token=token, save_lock=Lock(), aggregate_options={
        "usd_per_percent": usd_per_percent, "warn_threshold": warn_threshold, "crit_threshold": crit_threshold,
        "member_limit_percent": member_limit_percent,
    })
    server_class = _IPv6HTTPServer if ":" in host else ThreadingHTTPServer
    return server_class((host, port), handler)


def run_server(
    host: str, port: int, data_dir: str | Path, token: str | None = None,
    usd_per_percent: float | None = None, warn_threshold: float = 80.0, crit_threshold: float = 90.0,
    member_limit_percent: float = 25.0, members_config_path: str | Path | None = None,
) -> None:
    with create_server(host, port, data_dir, token, usd_per_percent, warn_threshold, crit_threshold,
                       member_limit_percent, members_config_path) as server:
        address = f"[{host}]" if ":" in host else host
        print(f"Codex 额度汇总服务 http://{address}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
