"""End-to-end checks with snapshots independent of the Codex log collector."""

import copy
from contextlib import redirect_stdout
from datetime import datetime, timezone
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
import plistlib
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import ModuleType
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from codex_quota.aggregator import (
    aggregate_snapshots, format_brief_report, format_text_report, load_members_config,
    load_snapshots_from_dir, write_snapshot_file,
)
from codex_quota.cli import main
from codex_quota.scheduler import generate_schedule_config, install_schedule
from codex_quota.server import create_server


_START = 1_800_000_000 // 3600 * 3600
_DAY = 24 * 3600
_RESET = _START + 7 * _DAY
_NOW = _START + 4 * _DAY


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _sample(offset, used, cost):
    return {
        "ts_epoch": _START + offset, "secondary_used_percent": used,
        "primary_used_percent": 1.0, "resets_at": _RESET,
        "cum_weighted_cost_usd": cost,
    }


def _bucket(offset, cost, used):
    return {
        "bucket_epoch": _START + offset, "weighted_cost_usd": cost,
        "events_counted": 1, "total_tokens": 100,
        "secondary_used_start": used, "secondary_used_end": used,
    }


def _snapshot(device_id, cost, weekly=50.0, *, name=None, os="Linux", reset=_RESET,
              generated=_NOW, observed=None, main=10.0, main_reset=_NOW + 3600,
              fingerprint="sha256:account-a", model="gpt-5", samples=(), buckets=()):
    if observed is None:
        observed = generated
    totals = {
        "weighted_cost_usd": cost, "events_counted": 2, "events_deduped": 0, "sessions_counted": 1,
        "input_tokens": 120, "uncached_input_tokens": 100, "cached_input_tokens": 20,
        "cache_write_input_tokens": 0, "output_tokens": 80, "reasoning_output_tokens": 15, "total_tokens": 200,
    }
    return {
        "schema_version": "1.0", "generated_at_epoch": generated, "generated_at": _iso(generated),
        "device": {"id": device_id, "display_name": name or device_id,
                   "os": os, "arch": "x86_64", "hostname_hash": "abc123"},
        "account_fingerprint": fingerprint, "plan_type": "plus",
        "window": {"start_epoch": reset - 7 * _DAY, "end_epoch": reset,
                   "resets_at": reset, "resets_at_iso": _iso(reset),
                   "window_minutes": 10080, "source": "rate_limits.secondary"},
        "rate_limits": {
            "primary": {"used_percent": main, "window_minutes": 300,
                        "resets_at": main_reset, "observed_at_epoch": observed},
            "secondary": {"used_percent": weekly, "window_minutes": 10080,
                          "resets_at": reset, "observed_at_epoch": observed},
        },
        "totals": totals, "by_model": {model: {**totals, "matched_rule": model, "is_fallback": False}},
        "hourly_buckets": list(buckets), "rate_limit_samples": list(samples),
    }


class AggregatorTests(unittest.TestCase):
    def test_concurrent_devices_share_one_official_quota_by_cost(self):
        snapshots = [
            _snapshot("mac-mini", 30, 85, name="Mac mini", os="Darwin", observed=_NOW - 3,
                      buckets=[_bucket(0, 30, 85)]),
            _snapshot("linux", 20, 60, name="Linux Server", buckets=[_bucket(0, 20, 60)]),
            _snapshot("windows", 10, 55, name="Windows Laptop", os="Windows", model="gpt-5-mini",
                      buckets=[_bucket(0, 10, 55)]),
        ]
        summary = aggregate_snapshots(snapshots, now_epoch=_NOW)
        account = summary["account"]
        devices = summary["devices"]
        self.assertEqual(account["secondary_used_percent"], 60)
        self.assertEqual(account["total_monitored_cost_usd"], 60)
        self.assertEqual(account["total_monitored_tokens"], 600)
        self.assertEqual(account["total_monitored_events"], 6)
        self.assertEqual(account["monitored_quota_points"], 60)
        self.assertIsNone(account["residual_quota_points"])
        self.assertEqual([device["display_name"] for device in devices], ["Mac mini", "Linux Server", "Windows Laptop"])
        for device, expected_points in zip(devices, [30, 20, 10]):
            self.assertAlmostEqual(device["share_of_monitored_percent"], expected_points / 60 * 100)
            self.assertAlmostEqual(device["quota_points_used"], expected_points)
        self.assertAlmostEqual(sum(device["share_of_used_percent"] for device in devices), 100)
        self.assertAlmostEqual(sum(device["quota_points_used"] for device in devices), 60)
        self.assertEqual([model["weighted_cost_usd"] for model in summary["models"]], [50, 10])
        self.assertAlmostEqual(summary["models"][0]["quota_points_used"], 50)
        self.assertEqual(summary["timeline"][0]["by_device"], {"mac-mini": 30, "linux": 20, "windows": 10})
        self.assertEqual(summary["timeline"][0]["total_cost_usd"], 60)

    def test_solo_calibration_and_concurrent_residual(self):
        a = _snapshot("device-a", 20, 20, samples=[
            _sample(900, 0, 0), _sample(1500, 2, 4), _sample(2100, 5, 10), _sample(3400, 20, 20),
        ], buckets=[_bucket(0, 20, 20)])
        b = _snapshot("device-b", 8, 20, samples=[_sample(3100, 7, 0), _sample(3400, 20, 8)],
                      buckets=[_bucket(0, 8, 20)])
        summary = aggregate_snapshots([a, b], now_epoch=_NOW)
        calibration = summary["calibration"]
        self.assertEqual(calibration["status"], "calibrated")
        self.assertEqual(calibration["confidence"], "medium")
        self.assertEqual(calibration["solo_intervals_used"], 2)
        self.assertEqual(calibration["solo_delta_percent_total"], 5)
        self.assertEqual(calibration["solo_delta_cost_usd_total"], 10)
        self.assertEqual(calibration["usd_per_percent"], 2)
        self.assertAlmostEqual(summary["account"]["residual_quota_points"], 6)
        self.assertAlmostEqual(summary["account"]["residual_share_of_used_percent"], 30)
        device_points = [device["quota_points_used"] for device in summary["devices"]]
        self.assertEqual(device_points, [10, 4])
        self.assertAlmostEqual(sum(device_points) + summary["account"]["residual_quota_points"], 20)

    def test_hourly_only_peer_blocks_a_solo_interval(self):
        snapshots = [
            _snapshot("sampler", 20, samples=[_sample(900, 0, 0), _sample(1800, 10, 20)]),
            _snapshot("hourly-only", 3, buckets=[_bucket(0, 3, 10)]),
        ]
        summary = aggregate_snapshots(snapshots, now_epoch=_NOW)
        self.assertEqual(summary["calibration"]["status"], "uncalibrated")
        self.assertEqual(summary["calibration"]["solo_intervals_used"], 0)

    def test_calibration_filters_outlier_and_uses_ratio_of_sums(self):
        snapshot = _snapshot("solo", 1014, samples=[
            _sample(0, 0, 0), _sample(600, 2, 2), _sample(1200, 5, 8),
            _sample(1800, 10, 23), _sample(2400, 11, 1014),
        ])
        summary = aggregate_snapshots([snapshot], now_epoch=_NOW)
        calibration = summary["calibration"]
        self.assertEqual(calibration["confidence"], "high")
        self.assertEqual(calibration["solo_intervals_used"], 3)
        self.assertAlmostEqual(calibration["usd_per_percent"], 2.3)

    def test_cross_week_exclusion_and_tolerance_boundary(self):
        snapshots = [
            _snapshot("old", 999, 98, reset=_RESET - 7 * _DAY, model="old-model",
                      buckets=[_bucket(-7 * _DAY, 999, 98)]),
            _snapshot("outside", 400, 99, reset=_RESET - 601),
            _snapshot("inside", 5, 35, reset=_RESET - 600),
            _snapshot("current", 10, 30, buckets=[_bucket(0, 10, 30)]),
        ]
        summary = aggregate_snapshots(snapshots, now_epoch=_NOW)
        self.assertEqual(summary["window"]["resets_at"], _RESET)
        self.assertEqual(summary["account"]["secondary_used_percent"], 35)
        self.assertEqual(summary["account"]["total_monitored_cost_usd"], 15)
        self.assertEqual(summary["account"]["total_monitored_tokens"], 400)
        rows = {row["id"]: row for row in summary["devices"]}
        self.assertFalse(rows["old"]["window_aligned"])
        self.assertFalse(rows["outside"]["window_aligned"])
        self.assertTrue(rows["inside"]["window_aligned"])
        self.assertEqual(rows["old"]["quota_points_used"], 0)
        self.assertEqual([model["model"] for model in summary["models"]], ["gpt-5"])
        self.assertEqual([bucket["bucket_epoch"] for bucket in summary["timeline"]], [_START])

    def test_mixed_stale_and_critical_alerts_with_latest_primary(self):
        stale = _snapshot("stale", 10, 98, generated=_NOW - 26 * 3600, main=99)
        fresh = _snapshot("fresh", 20, 92, main=86, fingerprint="sha256:account-b")
        summary = aggregate_snapshots([stale, fresh], now_epoch=_NOW)
        self.assertTrue(summary["account"]["mixed_accounts_warning"])
        self.assertEqual(summary["account"]["primary_used_percent"], 86)
        self.assertEqual(summary["account"]["primary_resets_at"], _NOW + 3600)
        alerts = {alert["code"]: alert["level"] for alert in summary["alerts"]}
        self.assertEqual(alerts, {"CRIT_WEEKLY_QUOTA": "critical", "HIGH_PRIMARY_QUOTA": "warning",
                                  "MIXED_ACCOUNTS": "warning", "STALE_DEVICES": "info", "MEMBER_QUOTA_EXCEEDED": "critical"})
        fresh["rate_limits"]["secondary"]["used_percent"] = 88
        summary = aggregate_snapshots([stale, fresh], now_epoch=_NOW)
        self.assertIn("HIGH_WEEKLY_QUOTA", {alert["code"] for alert in summary["alerts"]})

    def test_manual_override_caps_monitored_points_at_official_quota(self):
        snapshot = _snapshot("manual", 20, 10, samples=[_sample(900, 0, 0), _sample(1800, 9, 18)])
        summary = aggregate_snapshots([snapshot], now_epoch=_NOW, usd_per_percent=1)
        calibration = summary["calibration"]
        self.assertEqual(calibration["status"], "manual")
        self.assertEqual(calibration["confidence"], "manual")
        self.assertTrue(calibration["manual_override"])
        self.assertEqual(calibration["usd_per_percent"], 1.0)
        self.assertEqual(summary["account"]["monitored_quota_points"], 10)
        self.assertEqual(summary["account"]["residual_quota_points"], 0)

    def test_fallback_window_keeps_local_cost_without_official_observation(self):
        snapshot = _snapshot("local", 15)
        snapshot["window"].update(resets_at=None, resets_at_iso=None, end_epoch=_NOW, source="fallback_7d")
        snapshot["rate_limits"]["secondary"] = None
        summary = aggregate_snapshots([snapshot], now_epoch=_NOW)
        self.assertIsNone(summary["window"]["resets_at"])
        self.assertTrue(summary["devices"][0]["window_aligned"])
        self.assertEqual(summary["account"]["total_monitored_cost_usd"], 15)
        self.assertEqual(summary["account"]["secondary_used_percent"], 0)

    def test_load_directory_skips_malformed_and_temporary_files(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            (directory / "device_sample.json").write_text(json.dumps(_snapshot("sample", 1)), encoding="utf-8")
            (directory / "device_malformed.json").write_text("{", encoding="utf-8")
            (directory / "device_pending.json.tmp").write_text("{", encoding="utf-8")
            with self.assertWarnsRegex(RuntimeWarning, "device_malformed.json"):
                result = load_snapshots_from_dir(directory)
            self.assertEqual([snapshot["device"]["id"] for snapshot in result], ["sample"])

    def test_text_report_shows_progress_devices_models_residual_and_alerts(self):
        summary = aggregate_snapshots([_snapshot("device", 20, 90, name="Mac mini")], now_epoch=_NOW, usd_per_percent=1)
        report = format_text_report(summary)
        for fragment in ("[##################--] 90.0%", "3天 0小时 0分钟", "校准", "未监控残差",
                         "70.00 点", "Mac mini", "gpt-5", "CRIT_WEEKLY_QUOTA", "默认成员红线 25%",
                         "日均剩余预算", "20.00% / 25%", "35.00%（将触线）", "1.67 点/天"):
            self.assertIn(fragment, report)
        self.assertLess(report.index("日均剩余预算"), report.index("校准"))

    def test_member_limits_pace_and_brief_for_distinct_windows_machines(self):
        snapshots = [
            _snapshot("win-1", 25, 64, name="林工-Win台式机", os="Windows"),
            _snapshot("win-2", 20, 64, name="陈工-Win工作站", os="Windows", generated=_NOW - 5400),
            _snapshot("win-3", 16, 64, name="研究工作站", os="Windows"),
            _snapshot("win-4", 3, 64, name="备用机", os="Windows"),
            _snapshot("win-old", 100, 90, name="跨周机", os="Windows", reset=_RESET - 7 * _DAY),
        ]
        summary = aggregate_snapshots(snapshots, now_epoch=_NOW, usd_per_percent=1)
        self.assertEqual([row["id"] for row in summary["devices"]], ["win-1", "win-2", "win-3", "win-4", "win-old"])
        exceeded, near, pace, ok, old = summary["devices"]
        self.assertEqual([row["limit_status"] for row in summary["devices"]], ["exceeded", "approaching", "ok", "ok", "ok"])
        self.assertEqual(exceeded["limit_utilization_percent"], 100.0)
        self.assertEqual(exceeded["quota_remaining_to_limit"], 0.0)
        self.assertEqual(exceeded["daily_budget_to_limit"], 0.0)
        self.assertFalse(exceeded["will_exceed_at_current_pace"])
        self.assertEqual(near["stale_hours_ago"], 1.5)
        self.assertEqual(near["quota_remaining_to_limit"], 5.0)
        self.assertEqual(pace["projected_quota_points"], 28.0)
        self.assertTrue(pace["will_exceed_at_current_pace"])
        self.assertEqual(pace["daily_budget_to_limit"], 3.0)
        self.assertEqual(ok["projected_quota_points"], 5.25)
        self.assertIsNone(old["projected_quota_points"])
        self.assertEqual({key: summary["window"][key] for key in ("elapsed_days", "remaining_days", "progress_percent")},
                         {"elapsed_days": 4.0, "remaining_days": 3.0, "progress_percent": 57.14})
        self.assertEqual(summary["account"]["members_exceeded_count"], 1)
        self.assertEqual(summary["account"]["members_approaching_count"], 1)
        self.assertEqual(summary["account"]["members_projected_exceed_count"], 2)
        alerts = {alert["code"]: alert["level"] for alert in summary["alerts"]}
        self.assertEqual(alerts, {"MEMBER_QUOTA_EXCEEDED": "critical", "MEMBER_QUOTA_NEAR_LIMIT": "warning",
                                  "MEMBER_PACE_WARNING": "info"})
        brief = format_brief_report(summary)
        for fragment in ("默认成员红线 25%", "🔴 林工-Win台式机", "🟠 陈工-Win工作站",
                         "🟡 研究工作站", "🟢 备用机", "⚪ 跨周机", "预计 28%"):
            self.assertIn(fragment, brief)

    def test_pace_projection_starts_at_twelve_hours_and_budget_caps_last_hour(self):
        snapshot = _snapshot("member", 12, 12)
        for elapsed, expected in ((0.5 * _DAY - 1, None), (0.5 * _DAY, 100.0), (2 * _DAY, 42.0)):
            with self.subTest(elapsed=elapsed):
                summary = aggregate_snapshots([snapshot], now_epoch=_START + elapsed, usd_per_percent=1)
                self.assertEqual(summary["devices"][0]["projected_quota_points"], expected)
        for now, budget in ((_RESET - 1800, 312.0), (_RESET, 0.0), (_RESET + _DAY, 0.0)):
            with self.subTest(now=now):
                summary = aggregate_snapshots([snapshot], now_epoch=now, usd_per_percent=1)
                self.assertEqual(summary["devices"][0]["daily_budget_to_limit"], budget)
                self.assertLessEqual(summary["window"]["progress_percent"], 100)

    def test_member_config_renames_overrides_and_groups_with_no_old_week_leak(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "members.json"
            definition = {"default_limit_percent": 30, "members": {
                "desktop": {"group_as": "林工", "limit_percent": 22},
                "laptop": {"group_as": "林工", "limit_percent": 24},
                "old": {"group_as": "林工"},
                "station": {"display_name": "陈工", "limit_percent": 12},
            }}
            path.write_text(json.dumps(definition), encoding="utf-8")
            config = load_members_config(path)
        snapshots = [
            _snapshot("desktop", 12, 50, buckets=[_bucket(0, 12, 50)]),
            _snapshot("laptop", 11, 50, buckets=[_bucket(0, 11, 50)]),
            _snapshot("station", 10, 50), _snapshot("other", 5, 50),
            _snapshot("old", 999, 99, reset=_RESET - 7 * _DAY),
        ]
        summary = aggregate_snapshots(snapshots, now_epoch=_NOW, usd_per_percent=1, members_config=config)
        combined, renamed, other = summary["devices"]
        self.assertEqual(combined["member_name"], "林工")
        self.assertEqual(combined["quota_points_used"], 23)
        self.assertEqual(combined["member_limit_percent"], 22)
        self.assertEqual(combined["quota_remaining_to_limit"], -1)
        self.assertEqual(renamed["member_name"], "陈工")
        self.assertEqual(renamed["member_limit_percent"], 12)
        self.assertEqual(other["member_limit_percent"], 30)
        self.assertEqual(summary["account"]["member_limit_percent"], 30)
        self.assertEqual(summary["account"]["members_exceeded_count"], 1)
        self.assertEqual(summary["timeline"][0]["by_device"], {combined["id"]: 23})


class ServerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        config = self.directory / "members.json"
        config.write_text(json.dumps({"members": {"mac-mini": {"display_name": "林工", "limit_percent": 12}}}),
                          encoding="utf-8")
        server = create_server("127.0.0.1", 0, self.directory, token="local-test", usd_per_percent=2.0,
                               member_limit_percent=28, members_config_path=config)
        self.port = server.server_port
        patcher = patch("codex_quota.server._SnapshotHandler.log_message")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def _request(self, path, payload=None, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(f"http://127.0.0.1:{self.port}{path}", headers=headers, data=data)
        with urlopen(request, timeout=3) as response:
            return response.status, json.load(response), response.headers

    def test_snapshot_auth_validation_and_summary(self):
        status, body, _ = self._request("/api/health")
        self.assertEqual((status, body), (200, {"status": "ok"}))
        snapshot = _snapshot("Mac Mini", 20, 25)
        for provided in (None, "wrong-token"):
            with self.subTest(token=provided), self.assertRaises(HTTPError) as context:
                self._request("/api/snapshot", snapshot, token=provided)
            self.assertEqual(context.exception.code, 401)
            context.exception.close()
        self.assertEqual(sorted(item.name for item in self.directory.iterdir()), ["members.json"])
        for invalid in ({"device": {"id": "missing-totals"}}, {"device": {"id": []}, "totals": {}}, []):
            with self.subTest(payload=invalid), self.assertRaises(HTTPError) as context:
                self._request("/api/snapshot", invalid, token="local-test")
            self.assertEqual(context.exception.code, 400)
            context.exception.close()
        status, body, _ = self._request("/api/snapshot", snapshot, token="local-test")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "device_id": "mac-mini", "saved": "device_mac-mini.json"})
        self.assertEqual([item.name for item in self.directory.glob("device_*.json")], ["device_mac-mini.json"])

        status, summary, headers = self._request("/api/summary")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Access-Control-Allow-Origin"], "*")
        self.assertEqual(summary["calibration"]["status"], "manual")
        self.assertEqual(summary["account"]["residual_quota_points"], 15)
        self.assertEqual(summary["devices"][0]["id"], "mac-mini")
        self.assertEqual(summary["account"]["member_limit_percent"], 28)
        self.assertEqual(summary["devices"][0]["member_name"], "林工")
        self.assertEqual(summary["devices"][0]["member_limit_percent"], 12)
        status, devices, _ = self._request("/api/devices")
        self.assertEqual(status, 200)
        self.assertEqual(devices["devices"], summary["devices"])
        self.assertIn("generated_at", devices)

    def test_snapshot_body_limit(self):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        self.addCleanup(connection.close)
        connection.putrequest("POST", "/api/snapshot")
        connection.putheader("Authorization", "Bearer local-test")
        connection.putheader("Content-Length", str(2 * 1024 * 1024 + 1))
        connection.endheaders()
        with connection.getresponse() as response:
            self.assertEqual(response.status, 413)
        self.assertEqual(sorted(item.name for item in self.directory.iterdir()), ["members.json"])

    def test_same_device_upload_atomically_replaces_file(self):
        snapshot = _snapshot("device", 20)
        replacement = copy.deepcopy(snapshot)
        replacement["totals"]["weighted_cost_usd"] = 30
        for payload in (snapshot, replacement):
            status, _, _ = self._request("/api/snapshot", payload, token="local-test")
            self.assertEqual(status, 200)
        self.assertEqual(len(list(self.directory.glob("device_*.json"))), 1)
        self.assertEqual(load_snapshots_from_dir(self.directory), [replacement])

    def test_http_archive_preserves_previous_week_and_uses_generated_date_as_fallback(self):
        previous = _snapshot("member", 19, generated=_RESET - 1, buckets=[_bucket(0, 19, 19)],
                             samples=[_sample(10, 19, 19)])
        current = _snapshot("member", 2, reset=_RESET + 7 * _DAY, generated=_RESET + _DAY)
        fallback = _snapshot("member-other", 1, generated=_RESET + _DAY)
        fallback["window"].update(resets_at=None, resets_at_iso=None)
        older = _snapshot("member", 1, generated=_RESET - _DAY)
        for payload in (previous, older, current, fallback):
            status, _, _ = self._request("/api/snapshot", payload, token="local-test")
            self.assertEqual(status, 200)
        first_file = self.directory / "history" / _iso(_RESET)[:10] / "device_member.json"
        second_file = self.directory / "history" / _iso(_RESET + 7 * _DAY)[:10] / "device_member.json"
        fallback_file = self.directory / "history" / _iso(_RESET + _DAY)[:10] / "device_member-other.json"
        for path, cost in ((first_file, 19), (second_file, 2), (fallback_file, 1)):
            archived = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(archived["totals"]["weighted_cost_usd"], cost)
            self.assertNotIn("hourly_buckets", archived)
            self.assertNotIn("rate_limit_samples", archived)
        self.assertEqual(load_snapshots_from_dir(self.directory), [fallback, current])


class CliTests(unittest.TestCase):
    def _cli(self, *args):
        stdout = StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(main([str(arg) for arg in args]), 0)
        return stdout.getvalue()

    def test_cli_collect_names_shared_archive_and_backward_compatible_alias(self):
        def collect_local_snapshot(*, device_name, **options):
            return _snapshot("win", 16, 45, name=device_name, os="Windows")

        def write_snapshot(snapshot, directory):
            output = directory / f"device_{snapshot['device']['id']}.json"
            write_snapshot_file(snapshot, output)
            return output

        collector = ModuleType("codex_quota.collector")
        collector.collect_local_snapshot = collect_local_snapshot
        collector.write_snapshot = write_snapshot
        collector.push_snapshot_http = None
        with TemporaryDirectory() as folder, patch.dict(sys.modules, {"codex_quota.collector": collector}):
            directory = Path(folder)
            for flag, name in (("--member-name", "林工-Win台式机"), ("--device-name", "陈工-Win工作站")):
                self._cli("collect", flag, name, "--sync-dir", directory)
            local = load_snapshots_from_dir(directory)
            archives = load_snapshots_from_dir(directory / "history" / _iso(_RESET)[:10])
            self.assertEqual(len({snapshot["device"]["id"] for snapshot in local}), 2)
            names = {snapshot["device"]["display_name"] for snapshot in local}
            self.assertEqual(names, {"林工-Win台式机", "陈工-Win工作站"})
            self.assertEqual({snapshot["device"]["display_name"] for snapshot in archives}, names)

    def test_cli_report_member_limit_and_config_with_brief_and_init_members(self):
        with TemporaryDirectory() as folder:
            directory = Path(folder)
            write_snapshot_file(_snapshot("desktop-win-01", 22), directory / "device_desktop-win-01.json")
            self._cli("init-members", "--output", directory / "members.json")
            config = load_members_config(directory / "members.json")
            self.assertEqual(config["default_limit_percent"], 25)
            self.assertEqual(config["members"]["desktop-win-01"]["display_name"], "林工-Win台式机")
            result = json.loads(self._cli("report", "--sync-dir", directory, "--member-limit", "30", "--json"))
            self.assertEqual(result["account"]["member_limit_percent"], 30)
            brief = self._cli("report", "--sync-dir", directory, "--members-config", directory / "members.json", "--brief")
            self.assertIn("🔴 林工-Win台式机 50.00% / 25%", brief)
            schedule = self._cli("schedule", "--platform", "windows", "--member-name", "林工-Win台式机")
            self.assertIn("--member-name 林工-Win台式机", schedule)


class SchedulerTests(unittest.TestCase):
    def test_macos_launch_agent(self):
        config = generate_schedule_config("macos", Path("quota monitor.py"), sync_dir="Shared Quota",
                                          device_name="Mac & Mini", interval_minutes=20,
                                          python_executable="/usr/local/bin/python3")
        plist = plistlib.loads(config["content"].encode("utf-8"))
        self.assertEqual(config["filename"], "com.codex.quota.monitor.plist")
        self.assertEqual(plist["StartInterval"], 1200)
        self.assertEqual(plist["ProgramArguments"][0], "/usr/local/bin/python3")
        self.assertEqual(plist["ProgramArguments"][-2:], ["--member-name", "Mac & Mini"])
        self.assertIn("launchctl bootstrap", " ".join(config["install_commands"]))
        self.assertIn("launchctl bootout", " ".join(config["uninstall_commands"]))
        with TemporaryDirectory() as folder:
            output = Path(folder) / config["filename"]
            self.assertEqual(install_schedule(config, write_file=output), output)
            self.assertEqual(plistlib.loads(output.read_bytes()), plist)

    def test_linux_crontab(self):
        config = generate_schedule_config("linux", "quota monitor.py", interval_minutes=15,
                                          python_executable="python3", device_name="Desk %1")
        self.assertEqual(config["platform"], "linux")
        self.assertTrue(config["content"].startswith("*/15 * * * * python3 "))
        self.assertIn("--member-name 'Desk \\%1'", config["content"])
        self.assertIn("crontab -", " ".join(config["install_commands"]))
        advanced = generate_schedule_config("linux", "monitor.py", interval_minutes=7)
        self.assertTrue(advanced["content"].startswith("* * * * * "))
        self.assertIn("/ 60 \\% 7", advanced["content"])

    def test_windows_task_scheduler(self):
        config = generate_schedule_config("windows", r"C:\Program Files\Quota\monitor.py",
                                          server_url="http://monitor:8765", token="sample'token",
                                          device_name="林工-Win台式机",
                                          interval_minutes=10, python_executable=r"C:\Python\pythonw.exe")
        self.assertEqual(config["filename"], "codex-quota-monitor.ps1")
        self.assertIn("New-ScheduledTaskAction", config["content"])
        self.assertIn(r'"C:\Program Files\Quota\monitor.py"', config["content"])
        self.assertIn("sample''token", config["content"])
        self.assertIn("-RepetitionInterval (New-TimeSpan -Minutes 10)", config["content"])
        self.assertIn("Register-ScheduledTask", config["content"])
        self.assertIn("Unregister-ScheduledTask", " ".join(config["uninstall_commands"]))
        with TemporaryDirectory() as folder:
            output = install_schedule(config, write_file=Path(folder) / config["filename"])
            self.assertTrue(output.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertIn("林工-Win台式机", output.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
