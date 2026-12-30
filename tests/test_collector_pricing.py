import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from codex_quota.collector import collect_local_snapshot, push_snapshot_http, write_snapshot
from codex_quota.pricing import (
    DEFAULT_PRICING_TABLE,
    DEFAULT_PRICING_VERSION,
    compute_weighted_cost,
    export_default_pricing,
    load_pricing_table,
    resolve_model_pricing,
)


NOW = 1_800_000_000
WEEK = 7 * 24 * 60 * 60


def _row(timestamp, kind, payload):
    iso = datetime.fromtimestamp(timestamp, timezone.utc).isoformat().replace("+00:00", "Z")
    return {"timestamp": iso, "type": kind, "payload": payload}


def _usage(input_tokens, output_tokens=0, cached=0, cache_write=0, reasoning=0):
    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached,
        "cache_write_input_tokens": cache_write,
        "output_tokens": output_tokens,
        "reasoning_output_tokens": reasoning,
        "total_tokens": input_tokens + output_tokens,
    }


def _limit(used_percent, resets_at, window_minutes=None):
    return {"used_percent": used_percent, "window_minutes": window_minutes, "resets_at": resets_at}


def _token(timestamp, total=None, last=None, includes_reasoning=None, limits=None):
    info = None
    if total is not None or last is not None:
        info = {
            "total_token_usage": total,
            "last_token_usage": last,
            "last_usage_includes_reasoning": includes_reasoning,
        }
    return _row(timestamp, "event_msg", {"type": "token_count", "info": info, "rate_limits": limits})


class PricingTests(unittest.TestCase):
    def test_exact_normalized_prefix_and_default(self):
        rates, rule, fallback = resolve_model_pricing("gpt-5.4")
        self.assertEqual((rates["input"], rule, fallback), (2.50, "exact:gpt-5.4", False))
        self.assertEqual(resolve_model_pricing(" GPT-5.4 "), (rates, rule, fallback))

        rates, rule, fallback = resolve_model_pricing("gpt-6.3-experimental")
        self.assertEqual(rates, DEFAULT_PRICING_TABLE["models"]["gpt-6.3-astra"])
        self.assertEqual((rule, fallback), ("prefix:gpt-6.3", False))
        self.assertEqual(resolve_model_pricing("gpt-5-mini-new")[1], "prefix:gpt-5-mini")

        for model in (None, "unlisted-model"):
            self.assertEqual(
                resolve_model_pricing(model), (DEFAULT_PRICING_TABLE["default"], "fallback:default", True)
            )

    def test_custom_overrides_merge_and_default_export_matches(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pricing.json"
            path.write_text(
                json.dumps({
                    "version": "custom",
                    "models": {"gpt-5.4": {"input": 7}, "new-model": {"output": 20}},
                    "default": {"cached_input": 0.12},
                    "prefixes": [{"prefix": "gpt-6.3", "rates": {"output": 45}}],
                }),
                encoding="utf-8",
            )
            table = load_pricing_table(path)
            self.assertEqual(table["version"], "custom")
            self.assertEqual(table["models"]["gpt-5.4"]["input"], 7)
            self.assertEqual(table["models"]["gpt-5.4"]["output"], 15)
            self.assertEqual(resolve_model_pricing("new-model", table)[0]["cached_input"], 0.12)
            self.assertEqual(resolve_model_pricing("gpt-6.3-new", table)[0]["output"], 45)
            self.assertEqual(resolve_model_pricing("gpt-6.3-new", table)[0]["input"], 8)

            self.assertEqual(export_default_pricing(path), path)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), DEFAULT_PRICING_TABLE)
            self.assertEqual(load_pricing_table()["version"], DEFAULT_PRICING_VERSION)

        example = Path(__file__).resolve().parents[1] / "pricing.example.json"
        self.assertEqual(json.loads(example.read_text(encoding="utf-8")), DEFAULT_PRICING_TABLE)

    def test_cached_cache_write_and_reasoning_billing(self):
        base = (1_000_000, 300_000, 100_000, 200_000, 50_000)
        for flag in (True, None, False):
            with self.subTest(includes_reasoning=flag):
                result = compute_weighted_cost(*base, includes_reasoning=flag, model="gpt-5.4")
                self.assertEqual(result["uncached_input_tokens"], 700_000)
                self.assertEqual(result["cached_input_tokens"], 300_000)
                self.assertEqual(result["cache_write_input_tokens"], 100_000)
                self.assertEqual(result["billable_output_tokens"], 250_000 if flag is False else 200_000)
                self.assertAlmostEqual(result["cost_usd"], 5.8875 if flag is False else 5.1375)
        self.assertEqual(compute_weighted_cost(3, 5, 0, 0)["uncached_input_tokens"], 0)


class CollectorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)

    def _rollout(self, records, filename="rollout-test.jsonl"):
        sessions = self.home / "sessions" / "synthetic" / "nested"
        sessions.mkdir(parents=True, exist_ok=True)
        target = sessions / filename
        with target.open("w", encoding="utf-8", newline="\n") as stream:
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        return target

    def _collect(self, **kwargs):
        return collect_local_snapshot(self.home, now_epoch=NOW, **kwargs)

    def test_consecutive_duplicate_and_rotated_copy(self):
        same_usage = _usage(100, 10)
        records = [
            _row(NOW - 200, "session_meta", {"session_id": "session-one"}),
            _row(NOW - 199, "turn_context", {"model": "gpt-5.4"}),
            _token(NOW - 198, same_usage, same_usage),
            _token(NOW - 197, same_usage, same_usage),
            _token(NOW - 196, _usage(125, 13), _usage(25, 3)),
        ]
        self._rollout(records)
        self._rollout(records, "copy.jsonl")
        snapshot = self._collect()
        totals = snapshot["totals"]
        self.assertEqual((totals["events_counted"], totals["events_deduped"], totals["sessions_counted"]), (2, 4, 1))
        self.assertEqual(totals["total_tokens"], 138)
        self.assertEqual(snapshot["by_model"]["gpt-5.4"]["events_counted"], 2)

    def test_compaction_reset_delta_fallback_and_model_switch(self):
        self._rollout([
            _row(NOW - 200, "session_meta", {"id": "session-two"}),
            _row(NOW - 199, "turn_context", {"model": "gpt-5.4"}),
            _token(NOW - 198, _usage(100, 10), _usage(100, 10)),
            _token(NOW - 197, _usage(145, 17), _usage(45, 7)),
            _row(NOW - 196, "turn_context", {"model": "gpt-5-mini"}),
            _token(NOW - 195, _usage(25, 3, reasoning=2), _usage(25, 3, reasoning=2), False),
            _token(NOW - 194, _usage(32, 5, reasoning=3)),
            _token(NOW - 193, _usage(50, 5, reasoning=3), _usage(0)),
        ])
        snapshot = self._collect()
        self.assertEqual(snapshot["totals"]["events_counted"], 4)
        self.assertEqual(snapshot["totals"]["input_tokens"], 177)
        self.assertEqual(snapshot["totals"]["output_tokens"], 22)
        self.assertEqual(snapshot["totals"]["reasoning_output_tokens"], 3)
        mini = snapshot["by_model"]["gpt-5-mini"]
        self.assertEqual(mini["total_tokens"], 37)
        self.assertAlmostEqual(mini["weighted_cost_usd"], (32 * 0.25 + 7 * 2.0) / 1_000_000)

    def test_weekly_limits_boundaries_and_cumulative_cost(self):
        start = NOW - WEEK
        preferred = {"limit_id": "codex", "plan_type": "plus", "secondary": _limit(20, NOW)}
        later = {"limit_id": None, "plan_type": "plus", "secondary": _limit(21, NOW)}
        premium = {"limit_id": "premium", "plan_type": "irrelevant", "primary": None, "secondary": None}
        self._rollout([
            _row(start - 10, "session_meta", {"id": "session-three"}),
            _row(start - 9, "turn_context", {"model": "gpt-5.4"}),
            _token(start - 1, _usage(100), _usage(100)),
            _token(start, _usage(150), limits=preferred),
            _token(start, _usage(175), _usage(25)),
            _token(NOW - 1, _usage(175), _usage(25), limits=later),
            _token(NOW, _usage(200), _usage(25), limits=premium),
            _token(NOW + 1, _usage(400), _usage(200), limits=premium),
        ])
        snapshot = self._collect()
        self.assertEqual(snapshot["window"]["start_epoch"], start)
        self.assertEqual(snapshot["window"]["end_epoch"], NOW)
        self.assertEqual(snapshot["window"]["window_minutes"], 10080)
        self.assertEqual(snapshot["plan_type"], "plus")
        self.assertEqual(snapshot["rate_limits"]["secondary"]["used_percent"], 21)
        self.assertIsNone(snapshot["rate_limits"]["primary"])
        self.assertEqual(snapshot["totals"]["input_tokens"], 100)
        self.assertEqual(snapshot["totals"]["events_deduped"], 1)
        samples = snapshot["rate_limit_samples"]
        self.assertEqual([sample["secondary_used_percent"] for sample in samples], [20, 21])
        self.assertAlmostEqual(samples[0]["cum_weighted_cost_usd"], 75 * 2.5 / 1_000_000)
        self.assertAlmostEqual(samples[1]["cum_weighted_cost_usd"], 75 * 2.5 / 1_000_000)
        self.assertEqual(sum(bucket["events_counted"] for bucket in snapshot["hourly_buckets"]), 3)
        self.assertTrue(all(bucket["bucket_epoch"] % 3600 == 0 for bucket in snapshot["hourly_buckets"]))

    def test_preferred_weekly_window_and_explicit_reset(self):
        self._rollout([
            _token(NOW - 500, limits={"secondary": _limit(8, NOW, 60)}),
            _token(NOW - 400, limits={"limit_id": "premium", "secondary": _limit(30, NOW + WEEK)}),
            _token(NOW - 300, _usage(7), _usage(7)),
            _token(NOW - 200, _usage(15), _usage(8)),
        ])
        normal = self._collect()
        self.assertEqual(normal["window"]["start_epoch"], NOW - 3600)
        self.assertEqual(normal["window"]["resets_at"], NOW)
        self.assertEqual(normal["totals"]["input_tokens"], 15)
        explicit = self._collect(window_resets_at=NOW - 250)
        self.assertEqual(explicit["window"]["resets_at"], NOW - 250)
        self.assertEqual(explicit["window"]["source"], "explicit")
        self.assertEqual(explicit["totals"]["input_tokens"], 7)

    def test_fallback_window_with_valid_primary_and_old_mtime(self):
        path = self._rollout([
            _token(NOW - WEEK - 1, _usage(8), _usage(8)),
            _token(NOW - 1, _usage(20), _usage(12)),
            _token(NOW, limits={"primary": _limit(15, NOW + 300, 300), "secondary": _limit("bad", NOW)}),
        ])
        os.utime(path, (1_000_000_000, 1_000_000_000))
        snapshot = self._collect()
        self.assertEqual(snapshot["window"]["source"], "fallback_7d")
        self.assertEqual(snapshot["window"]["start_epoch"], NOW - WEEK)
        self.assertEqual(snapshot["window"]["end_epoch"], NOW)
        self.assertEqual(snapshot["rate_limits"]["primary"]["used_percent"], 15)
        self.assertIsNone(snapshot["rate_limits"]["secondary"])
        self.assertEqual(snapshot["by_model"]["unknown"]["input_tokens"], 12)

    def test_sample_cap_preserves_first_last_and_order(self):
        reset = _limit(0, NOW)
        rows = []
        for index in range(510):
            secondary = {**reset, "used_percent": index / 10}
            rows.append(_token(NOW - 510 + index, limits={"secondary": secondary}))
        self._rollout(rows)
        values = [sample["secondary_used_percent"] for sample in self._collect()["rate_limit_samples"]]
        self.assertEqual(len(values), 500)
        self.assertEqual(values, sorted(values))
        self.assertEqual((values[0], values[-1]), (0, 50.9))

    def test_privacy_allowlist_and_fingerprints(self):
        prompt = "PROMPT-SECRET\u2603"
        account = "ACCOUNT-SECRET-00515"
        cwd = "/tmp/CWD-SECRET"
        tool = 'TOOL-SECRET with an escaped "type" field'
        hostname = "HOST-SECRET"
        tool_row = _row(NOW - 3, "custom_tool_call", {"input": tool, "info": {"total_tokens": 90000}})
        self._rollout([
            _row(NOW - 9, "session_meta", {"id": "PRIVATE-SESSION", "cwd": cwd, "creator_account_id": account}),
            _row(NOW - 8, "turn_context", {"model": "gpt-5.4", "cwd": cwd}),
            _row(NOW - 4, "response_item", {"type": "message", "message": prompt}),
            {"payload": tool_row["payload"], "type": tool_row["type"], "timestamp": tool_row["timestamp"]},
            _token(NOW - 2, _usage(11, 2), _usage(11, 2)),
        ])
        real_loads = json.loads

        def check_allowed_decode(data, *args, **kwargs):
            for secret in (prompt, cwd, tool):
                encoded_secret = json.dumps(secret, ensure_ascii=False)[1:-1].encode("utf-8")
                self.assertNotIn(encoded_secret, data)
            return real_loads(data, *args, **kwargs)

        with patch("codex_quota.collector.socket.gethostname", return_value=hostname), patch(
            "codex_quota.collector.json.loads", side_effect=check_allowed_decode
        ):
            snapshot = self._collect()
        serialized = json.dumps(snapshot, ensure_ascii=False)
        for secret in (prompt, account, cwd, tool, hostname, "PRIVATE-SESSION"):
            self.assertNotIn(secret, serialized)
        expected_hash = hashlib.sha256(account.encode("utf-8")).hexdigest()[:12]
        self.assertEqual(snapshot["account_fingerprint"], "sha256:" + expected_hash)
        self.assertEqual(snapshot["device"]["hostname_hash"], hashlib.sha256(hostname.encode("utf-8")).hexdigest()[:12])
        self.assertEqual(snapshot["totals"]["total_tokens"], 13)
        self.assertEqual(snapshot["privacy_audit"], dict.fromkeys(
            ("contains_prompts", "contains_paths", "contains_raw_account_id"), False
        ))

    def test_write_snapshot_replaces_atomically(self):
        output = self.home / "output"
        snapshot = self._collect(device_name="Work Station 1")
        target = write_snapshot(snapshot, output)
        self.assertEqual(target, output / "device_work-station-1.json")
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), snapshot)
        replacement = {**snapshot, "generated_at_epoch": NOW + 1}
        real_replace = os.replace

        def check_atomic_replace(source, destination):
            self.assertEqual(source.parent, target.parent)
            self.assertEqual(destination, target)
            self.assertEqual(json.loads(source.read_text(encoding="utf-8")), replacement)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), snapshot)
            real_replace(source, destination)

        with patch("codex_quota.pricing.os.replace", side_effect=check_atomic_replace) as replace:
            self.assertEqual(write_snapshot(replacement, output), target)
        replace.assert_called_once()
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), replacement)
        self.assertEqual(list(output.iterdir()), [target])

    def test_snapshot_http_posts_utf8_json_with_bearer(self):
        snapshot = self._collect(device_name="设备")
        with patch("codex_quota.collector.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.read.return_value = b'{"ok":true}'
            self.assertEqual(push_snapshot_http(snapshot, "https://monitor.invalid/", "private", 2.0), {"ok": True})
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://monitor.invalid/api/snapshot")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer private")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 2.0)
        self.assertEqual(json.loads(request.data.decode("utf-8")), snapshot)


if __name__ == "__main__":
    unittest.main()
