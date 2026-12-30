"""Collect numeric usage and rate-limit observations from local Codex sessions."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import socket
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from typing import Iterator
from urllib.request import Request, urlopen

from .pricing import _write_json, compute_weighted_cost, load_pricing_table

_WEEK_MINUTES = 7 * 24 * 60
_TOKEN_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)
_TOKEN_KEYS = tuple(key.encode("ascii") for key in _TOKEN_FIELDS)
_EMPTY_USAGE = (0,) * len(_TOKEN_FIELDS)
_SAFE_LABEL = re.compile(r"[a-zA-Z0-9_.-]{1,128}")
_JSON_STRING = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"')
_JSON_STRUCTURE = re.compile(rb'["\[\]{}]')
_JSON_SPACES = re.compile(rb"[ \t\r\n]*")
_JSON_SCALAR = re.compile(rb"[^,}\] \t\r\n]+")
_HEADER = re.compile(
    rb'\s*\{\s*"timestamp"\s*:\s*"[0-9TtZz:+.\-]+"\s*,\s*"type"\s*:\s*"([a-z_]+)"'
)
_EVENT_HEADER = re.compile(rb'\s*,\s*"payload"\s*:\s*\{\s*"type"\s*:\s*"([a-z_]+)"')
_EVENT_TYPES = (b"session_meta", b"turn_context", b"event_msg")


@dataclass
class _TokenEvent:
    session: str
    timestamp_iso: str
    ts: float
    model: str
    total: tuple[int, ...] | None
    last: tuple[int, ...] | None
    includes_reasoning: bool
    primary: dict | None
    secondary: dict | None
    plan: str | None
    preferred_limit: bool


def resolve_codex_home(codex_home: str | Path | None = None) -> Path:
    """Resolve Codex home from an explicit path, the environment, or the user home."""
    if codex_home is not None:
        return Path(codex_home).expanduser()
    configured = os.environ.get("CODEX_HOME")
    return Path(configured).expanduser() if configured else Path.home() / ".codex"


def sanitize_device_id(name: str) -> str:
    """Return an identifier suitable for use in a snapshot filename."""
    return re.sub(r"[^a-z0-9_-]+", "-", name.lower()).strip("-_") or "device"


def _hash_prefix(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat().replace("+00:00", "Z")


def _epoch(value: str | None) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        timestamp = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def _space_end(line: bytes, start: int) -> int:
    return _JSON_SPACES.match(line, start).end()


def _value_end(line: bytes, start: int) -> int:
    """Find the end of a JSON value without decoding it or extracting its text."""
    first = line[start:start + 1]
    if first == b'"':
        match = _JSON_STRING.match(line, start)
        if match is not None:
            return match.end()
    elif first in (b"{", b"["):
        closing = [b"}" if first == b"{" else b"]"]
        position = start + 1
        while closing:
            match = _JSON_STRUCTURE.search(line, position)
            if match is None:
                break
            delimiter = match[0]
            position = match.end()
            if delimiter == b'"':
                string = _JSON_STRING.match(line, match.start())
                if string is None:
                    break
                position = string.end()
            elif delimiter in (b"{", b"["):
                closing.append(b"}" if delimiter == b"{" else b"]")
            elif delimiter != closing.pop():
                break
            if not closing:
                return position
    else:
        match = _JSON_SCALAR.match(line, start)
        if match is not None:
            return match.end()
    raise ValueError("Incomplete or invalid JSON value")


def _fields(line: bytes, start: int, keys: tuple[bytes, ...]) -> dict:
    """Locate allowlisted fields in one object by byte offset."""
    start = _space_end(line, start)
    if line[start:start + 1] != b"{":
        return {}
    found = {}
    position = _space_end(line, start + 1)
    while line[position:position + 1] != b"}":
        name = _JSON_STRING.match(line, position)
        if name is None:
            raise ValueError("Invalid JSON object key")
        colon = _space_end(line, name.end())
        if line[colon:colon + 1] != b":":
            raise ValueError("Invalid JSON object field")
        field_start = _space_end(line, colon + 1)
        field_end = _value_end(line, field_start)
        key = line[name.start() + 1:name.end() - 1]
        if key in keys:
            found[key] = (field_start, field_end)
        position = _space_end(line, field_end)
        delimiter = line[position:position + 1]
        if delimiter == b"}":
            break
        if delimiter != b",":
            raise ValueError("Invalid JSON object delimiter")
        position = _space_end(line, position + 1)
    return found


def _object(line: bytes, fields: dict, key: bytes, keys: tuple[bytes, ...]) -> dict:
    return _fields(line, fields[key][0], keys) if key in fields else {}


def _scalar(line: bytes, fields: dict, key: bytes):
    if key not in fields:
        return None
    start, end = fields[key]
    if line[start:start + 1] in (b"{", b"["):
        return None
    return json.loads(line[start:end])


def _label(value) -> str | None:
    return value if isinstance(value, str) and _SAFE_LABEL.fullmatch(value) else None


def _usage(line: bytes, fields: dict, key: bytes) -> tuple[int, ...] | None:
    values = _object(line, fields, key, _TOKEN_KEYS)
    if not values:
        return None
    numbers = (_scalar(line, values, token_key) for token_key in _TOKEN_KEYS)
    return tuple(max(0, number) if type(number) is int else 0 for number in numbers)


def _valid_number(value) -> bool:
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _limit(line: bytes, limits: dict, key: bytes, observed_at: float) -> dict | None:
    fields = _object(line, limits, key, (b"used_percent", b"window_minutes", b"resets_at"))
    used = _scalar(line, fields, b"used_percent")
    resets_at = _scalar(line, fields, b"resets_at")
    if not _valid_number(used) or not _valid_number(resets_at):
        return None
    if not -62_135_596_800 <= resets_at < 253_402_300_800:
        return None
    minutes = _scalar(line, fields, b"window_minutes")
    if not _valid_number(minutes) or minutes <= 0:
        minutes = _WEEK_MINUTES if key == b"secondary" else None
    return {
        "used_percent": used,
        "window_minutes": minutes,
        "resets_at": resets_at,
        "observed_at_epoch": observed_at,
    }


def _token_event(line: bytes, root: dict, payload: dict, session: str, model: str) -> _TokenEvent | None:
    timestamp = _scalar(line, root, b"timestamp")
    observed_at = _epoch(timestamp)
    if observed_at is None:
        return None
    limits = _object(line, payload, b"rate_limits", (b"primary", b"secondary", b"plan_type", b"limit_id"))
    info = _object(line, payload, b"info", (b"total_token_usage", b"last_token_usage", b"last_usage_includes_reasoning"))
    return _TokenEvent(
        session=session,
        timestamp_iso=timestamp,
        ts=observed_at,
        model=model,
        total=_usage(line, info, b"total_token_usage"),
        last=_usage(line, info, b"last_token_usage"),
        includes_reasoning=_scalar(line, info, b"last_usage_includes_reasoning") is not False,
        primary=_limit(line, limits, b"primary", observed_at),
        secondary=_limit(line, limits, b"secondary", observed_at),
        plan=_label(_scalar(line, limits, b"plan_type")),
        preferred_limit=_scalar(line, limits, b"limit_id") in ("codex", None),
    )


def _scan_file(path: Path, file_number: int, accounts: dict) -> Iterator[_TokenEvent]:
    session = f"file:{file_number}"
    model = "unknown"
    try:
        with path.open("rb") as handle:
            for line in handle:
                try:
                    # Standard rollouts put the record type first after the timestamp.
                    # Ignore unrelated records before walking any payload structure.
                    header = _HEADER.match(line)
                    if header and header[1] not in _EVENT_TYPES:
                        continue
                    if header and header[1] == b"event_msg":
                        event_header = _EVENT_HEADER.match(line, header.end())
                        if event_header and event_header[1] != b"token_count":
                            continue
                    root = _fields(line, 0, (b"type", b"timestamp", b"payload"))
                    kind = _scalar(line, root, b"type")
                    if kind == "session_meta":
                        meta = _object(line, root, b"payload", (b"id", b"session_id", b"creator_account_id"))
                        session_id = _scalar(line, meta, b"id") or _scalar(line, meta, b"session_id")
                        if isinstance(session_id, str) and session_id:
                            session = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
                        fingerprint = _account_fingerprint(line, meta)
                        if fingerprint is not None:
                            accounts[session] = (_epoch(_scalar(line, root, b"timestamp")), fingerprint)
                    elif kind == "turn_context":
                        context = _object(line, root, b"payload", (b"model",))
                        model = _label(_scalar(line, context, b"model")) or model
                    elif kind == "event_msg":
                        payload = _object(line, root, b"payload", (b"type", b"info", b"rate_limits"))
                        if _scalar(line, payload, b"type") == "token_count":
                            event = _token_event(line, root, payload, session, model)
                            if event is not None:
                                yield event
                except (ValueError, OverflowError):
                    # Rollouts can end with a partial write while Codex is active.
                    continue
    except OSError:
        # A rollout can move or disappear as sessions are archived.
        return


def _account_fingerprint(line: bytes, meta: dict) -> str | None:
    value = _scalar(line, meta, b"creator_account_id")
    return f"sha256:{_hash_prefix(value)}" if isinstance(value, str) and value else None


def _session_files(home: Path) -> list[tuple[float, Path]]:
    candidates = []
    for path in (home / "sessions").rglob("*.jsonl"):
        try:
            if path.is_file():
                candidates.append((path.stat().st_mtime, path))
        except OSError:
            continue
    return sorted(candidates, reverse=True)


def _window(now: float, explicit_reset: int | None, latest: _TokenEvent | None) -> dict:
    secondary = latest.secondary if latest else None
    minutes = secondary["window_minutes"] if secondary else _WEEK_MINUTES
    if explicit_reset is not None:
        reset = explicit_reset
        source = "explicit"
    elif secondary:
        reset = secondary["resets_at"]
        source = "rate_limit_secondary"
    else:
        reset = None
        source = "fallback_7d"
    end = now if reset is None else reset
    return {
        "start_epoch": end - minutes * 60,
        "end_epoch": end,
        "resets_at": reset,
        "resets_at_iso": None if reset is None else _iso(reset),
        "window_minutes": minutes,
        "source": source,
    }


def _empty_totals() -> dict:
    return {"weighted_cost_usd": 0.0, "events_counted": 0, "uncached_input_tokens": 0, **dict.fromkeys(_TOKEN_FIELDS, 0)}


def _new_bucket(epoch: int) -> dict:
    return {
        "bucket_epoch": epoch,
        "bucket_iso": _iso(epoch),
        "weighted_cost_usd": 0.0,
        "events_counted": 0,
        "total_tokens": 0,
        "secondary_used_start": None,
        "secondary_used_end": None,
    }


def _bucket(buckets: dict, timestamp: float) -> dict:
    epoch = math.floor(timestamp / 3600) * 3600
    if epoch not in buckets:
        buckets[epoch] = _new_bucket(epoch)
    return buckets[epoch]


def _compact_samples(samples: list[dict]) -> list[dict]:
    if len(samples) <= 1:
        return samples
    kept = [samples[0]]
    for previous, current in zip(samples, samples[1:-1]):
        if current["secondary_used_percent"] != previous["secondary_used_percent"]:
            kept.append(current)
    kept.append(samples[-1])
    if len(kept) <= 500:
        return kept
    # A window can have more changes than the format permits. Keep both ends
    # and sample the intervening changes evenly by position.
    return [kept[index * (len(kept) - 1) // 499] for index in range(500)]


def _usage_delta(event: _TokenEvent, previous: dict, seen: set) -> tuple[tuple[int, ...] | None, bool]:
    baseline = previous.get(event.session, _EMPTY_USAGE)
    if event.total is not None:
        key = (event.session, event.timestamp_iso, event.total)
        duplicate = key in seen or previous.get(event.session) == event.total
        if key not in seen:
            previous[event.session] = event.total
            seen.add(key)
        if duplicate:
            return None, True
    if event.last is not None:
        return event.last, False
    if event.total is not None:
        return tuple(max(0, current - prior) for current, prior in zip(event.total, baseline)), False
    return None, False


def _accumulate_usage(usage: tuple[int, ...], event: _TokenEvent, pricing: dict, totals: dict, models: dict, bucket: dict) -> None:
    tokens = dict(zip(_TOKEN_FIELDS, usage))
    cost = compute_weighted_cost(
        usage[0], usage[1], usage[2], usage[3], usage[4], event.includes_reasoning, event.model, pricing
    )
    if event.model not in models:
        models[event.model] = {
            **_empty_totals(),
            "matched_rule": cost["matched_rule"],
            "is_fallback": cost["is_fallback"],
        }
    tokens["uncached_input_tokens"] = cost["uncached_input_tokens"]
    for aggregate in (totals, models[event.model]):
        for key, value in tokens.items():
            aggregate[key] += value
    for aggregate in (totals, models[event.model], bucket):
        aggregate["events_counted"] += 1
        aggregate["weighted_cost_usd"] += cost["cost_usd"]
    bucket["total_tokens"] += tokens["total_tokens"]


def _sample(event: _TokenEvent, cumulative: float) -> dict:
    limit = event.secondary or event.primary
    return {
        "ts_epoch": event.ts,
        "secondary_used_percent": event.secondary["used_percent"] if event.secondary else None,
        "primary_used_percent": event.primary["used_percent"] if event.primary else None,
        "resets_at": limit["resets_at"],
        "cum_weighted_cost_usd": cumulative,
    }


def _summarize(events: list[_TokenEvent], window: dict, pricing: dict, accounts: dict) -> dict:
    totals = {**_empty_totals(), "events_deduped": 0, "sessions_counted": 0}
    models, buckets, previous = {}, {}, {}
    seen, sessions = set(), set()
    rate_limits = {"primary": None, "secondary": None}
    samples, primary_only_samples = [], []
    account = None
    plan = None
    plan_priority = None
    start, end = window["start_epoch"], window["end_epoch"]
    for ts, entries in groupby(sorted(events, key=lambda event: event.ts), key=lambda event: event.ts):
        if ts > end:
            break
        observations = []
        in_window = ts >= start
        for event in entries:
            usage, duplicate = _usage_delta(event, previous, seen)
            if not in_window:
                continue
            totals["events_deduped"] += duplicate
            if usage and any(usage):
                sessions.add(event.session)
                _accumulate_usage(usage, event, pricing, totals, models, _bucket(buckets, ts))
            if event.session in accounts:
                account = accounts[event.session][1]
            if event.plan is not None:
                priority = (bool(event.primary or event.secondary), event.preferred_limit, event.ts)
                if plan_priority is None or priority >= plan_priority:
                    plan = event.plan
                    plan_priority = priority
            if event.primary or event.secondary:
                observations.append(event)
        for event in observations:
            if event.primary:
                rate_limits["primary"] = event.primary
            if event.secondary:
                rate_limits["secondary"] = event.secondary
                used = event.secondary["used_percent"]
                bucket = _bucket(buckets, ts)
                if bucket["secondary_used_start"] is None:
                    bucket["secondary_used_start"] = used
                bucket["secondary_used_end"] = used
            sample = _sample(event, totals["weighted_cost_usd"])
            if event.secondary:
                samples.append(sample)
            else:
                primary_only_samples.append(sample)
    totals["sessions_counted"] = len(sessions)
    if account is None and accounts:
        def metadata_timestamp(entry):
            return entry[0] if entry[0] is not None else -math.inf

        account = max(accounts.values(), key=metadata_timestamp)[1]
    return {
        "account_fingerprint": account,
        "plan_type": plan,
        "rate_limits": rate_limits,
        "totals": totals,
        "by_model": models,
        "hourly_buckets": [buckets[epoch] for epoch in sorted(buckets)],
        "rate_limit_samples": _compact_samples(samples or primary_only_samples),
    }


def collect_local_snapshot(
    codex_home: str | Path | None = None,
    device_name: str | None = None,
    pricing_path: str | Path | None = None,
    now_epoch: float | None = None,
    window_resets_at: int | None = None,
) -> dict:
    """Collect a device snapshot containing allowlisted metrics only."""
    now = time.time() if now_epoch is None else now_epoch
    pricing = load_pricing_table(pricing_path)
    hostname_hash = _hash_prefix(socket.gethostname())
    display_name = device_name or f"device-{hostname_hash}"
    latest = None
    events, accounts = [], {}
    for file_number, (mtime, path) in enumerate(_session_files(resolve_codex_home(codex_home))):
        if now_epoch is None and latest and latest.preferred_limit:
            start = _window(now, window_resets_at, latest)["start_epoch"]
            if mtime < start - 86_400:
                break
        for event in _scan_file(path, file_number, accounts):
            events.append(event)
            if event.secondary and (latest is None or (event.preferred_limit, event.ts) > (latest.preferred_limit, latest.ts)):
                latest = event

    window = _window(now, window_resets_at, latest)
    return {
        "schema_version": "1.0",
        "generated_at": _iso(now),
        "generated_at_epoch": now,
        "device": {
            "id": sanitize_device_id(display_name),
            "display_name": display_name,
            "os": platform.system(),
            "arch": platform.machine(),
            "hostname_hash": hostname_hash,
        },
        "window": window,
        **_summarize(events, window, pricing, accounts),
        "privacy_audit": {
            "contains_prompts": False,
            "contains_paths": False,
            "contains_raw_account_id": False,
        },
    }


def write_snapshot(snapshot: dict, output_dir: str | Path) -> Path:
    """Atomically publish the device snapshot in the requested directory."""
    device_id = snapshot["device"]["id"]
    if device_id != sanitize_device_id(device_id):
        raise ValueError("Snapshot has an invalid device id")
    return _write_json(Path(output_dir).expanduser() / f"device_{device_id}.json", snapshot)


def push_snapshot_http(snapshot: dict, server_url: str, token: str | None = None, timeout: float = 10.0) -> dict:
    """Post a device snapshot to the monitoring server and decode its reply."""
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "codex-quota-monitor/1.2",
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        f"{server_url.rstrip('/')}/api/snapshot",
        data=json.dumps(snapshot, ensure_ascii=False, allow_nan=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))
