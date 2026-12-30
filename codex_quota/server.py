"""Threaded HTTP snapshot ingestion and presentation."""

from __future__ import annotations

from functools import partial
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import socket
from threading import Lock
from urllib.parse import urlsplit

from .aggregator import (
    aggregate_snapshots, archive_snapshot, load_members_config, load_snapshots_from_dir, write_snapshot_file,
)


_MAX_BODY = 2 * 1024 * 1024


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


class _SnapshotHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, data_dir, token, aggregate_options, save_lock, **kwargs):
        self.data_dir = data_dir
        self.token = token
        self.aggregate_options = aggregate_options
        self.save_lock = save_lock
        super().__init__(*args, **kwargs)

    def _respond(self, status, body, content_type, *, cors=False, **headers):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, payload, *, cors=False, **headers):
        body = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("utf-8")
        self._respond(status, body, "application/json; charset=utf-8", cors=cors, **headers)

    def _summary(self):
        return aggregate_snapshots(load_snapshots_from_dir(self.data_dir), **self.aggregate_options)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/health":
            self._json(200, {"status": "ok"})
            return
        if path not in ("/api/summary", "/api/devices", "/", "/dashboard", "/intro"):
            self._json(404, {"error": "not found"})
            return

        summary = self._summary()
        if path == "/api/summary":
            self._json(200, summary, cors=True)
        elif path == "/api/devices":
            self._json(200, {"devices": summary["devices"], "generated_at": summary["generated_at"]}, cors=True)
        else:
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
                self._json(200, summary)
                return
            self._respond(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def do_POST(self):
        if urlsplit(self.path).path != "/api/snapshot":
            self._json(404, {"error": "not found"})
            return
        authorization = self.headers.get("Authorization", "").encode("utf-8")
        if self.token is not None and not hmac.compare_digest(authorization, f"Bearer {self.token}".encode("utf-8")):
            self._json(401, {"error": "unauthorized"}, **{"WWW-Authenticate": "Bearer"})
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
            if length <= 0:
                raise ValueError
        except ValueError:
            self._json(400, {"error": "invalid Content-Length"})
            return
        if length > _MAX_BODY:
            self._json(413, {"error": "snapshot exceeds 2 MiB"})
            return
        try:
            payload = self.rfile.read(length)
            if len(payload) != length:
                raise ValueError
            snapshot = json.loads(payload, parse_constant=_reject_json_constant)
            device = snapshot.get("device") if isinstance(snapshot, dict) else None
            device_id = device.get("id") if isinstance(device, dict) else None
            if not isinstance(device_id, str) or not device_id.strip() or not isinstance(snapshot.get("totals"), dict):
                raise ValueError
            device_id = _sanitize_device_id(device_id)
            snapshot["device"]["id"] = device_id
            filename = f"device_{device_id}.json"
            with self.save_lock:
                archive_snapshot(snapshot, self.data_dir)
                write_snapshot_file(snapshot, self.data_dir / filename)
        except (ValueError, RecursionError):
            self._json(400, {"error": "invalid snapshot JSON or missing device.id or totals"})
            return
        except OSError:
            self._json(500, {"error": "could not save snapshot"})
            return
        self._json(200, {"ok": True, "device_id": device_id, "saved": filename})


class _IPv6HTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def create_server(
    host: str, port: int, data_dir: str | Path, token: str | None = None,
    usd_per_percent: float | None = None, warn_threshold: float = 80.0, crit_threshold: float = 90.0,
    member_limit_percent: float = 25.0, members_config_path: str | Path | None = None,
) -> ThreadingHTTPServer:
    directory = Path(data_dir).expanduser().resolve()
    members_config = load_members_config(members_config_path)
    directory.mkdir(parents=True, exist_ok=True)
    handler = partial(_SnapshotHandler, data_dir=directory, token=token, save_lock=Lock(), aggregate_options={
        "usd_per_percent": usd_per_percent, "warn_threshold": warn_threshold, "crit_threshold": crit_threshold,
        "member_limit_percent": member_limit_percent, "members_config": members_config,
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
