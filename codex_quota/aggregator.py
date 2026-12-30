"""Aggregate per-device usage snapshots into an account-wide estimate."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
from statistics import median
import tempfile
import time
import warnings


_WINDOW_TOLERANCE = 600
_ACTIVITY_PADDING = 300
_WEEK_MINUTES = 7 * 24 * 60
_DAY_SECONDS = 24 * 3600
_USAGE_FIELDS = (
    "events_counted", "input_tokens", "uncached_input_tokens",
    "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
    "reasoning_output_tokens", "total_tokens",
)


def _number(value, default=None):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if math.isfinite(value):
                return value
        except OverflowError:
            pass
    return default


def _usage(record, key):
    return max(0, _number(record.get(key), 0))


def _object(value):
    return value if isinstance(value, dict) else {}


def _records(value):
    if isinstance(value, list):
        return (item for item in value if isinstance(item, dict))
    return ()


def _iso(epoch):
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(epoch, timezone.utc).isoformat().replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return None


def _valid_snapshot(snapshot):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("totals"), dict):
        return False
    device_id = _object(snapshot.get("device")).get("id")
    return isinstance(device_id, str) and bool(device_id.strip())


def load_snapshots_from_dir(sync_dir: str | Path) -> list[dict]:
    """Load complete snapshot files, warning when a file cannot be used."""
    snapshots = []
    for path in sorted(Path(sync_dir).glob("device_*.json")):
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
            if not _valid_snapshot(snapshot):
                raise ValueError("快照缺少 device.id 或 totals")
        except (OSError, UnicodeError, ValueError, RecursionError) as error:
            warnings.warn(f"跳过快照 {path.name}（{error}）", RuntimeWarning, stacklevel=2)
            continue
        snapshots.append(snapshot)
    return snapshots


def _member_limit(value):
    limit = _number(value, 0)
    if not 0 < limit <= 100:
        raise ValueError("成员红线须大于 0% 且不超过 100%。")
    return float(limit)


def load_members_config(path: str | Path | None) -> dict | None:
    """Load optional rules keyed by the device IDs in the snapshots."""
    if path is None:
        return None
    config = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("members", {}), dict):
        raise ValueError("成员配置须为包含 members 对象的 JSON 对象。")
    if "default_limit_percent" in config:
        _member_limit(config["default_limit_percent"])
    for device_id, rule in config.get("members", {}).items():
        if not isinstance(rule, dict) or not device_id.strip():
            raise ValueError("members 中的每个设备 ID 须对应一个配置对象。")
        if "limit_percent" in rule:
            _member_limit(rule["limit_percent"])
        for key in ("display_name", "group_as"):
            if key in rule and (not isinstance(rule[key], str) or not rule[key].strip()):
                raise ValueError(f"成员配置中的 {key} 须为非空字符串。")
    return config


def write_snapshot_file(snapshot: dict, destination: Path) -> None:
    """Publish a snapshot by replacing its destination within one directory."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".tmp", delete=False, mode="w", encoding="utf-8") as stream:
            temporary = Path(stream.name)
            json.dump(snapshot, stream, ensure_ascii=True, allow_nan=False)
            stream.write("\n")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def archive_snapshot(snapshot: dict, directory: str | Path) -> Path | None:
    """Save the latest compact snapshot for a device and reset date."""
    window = _object(snapshot.get("window"))
    dates = (window.get("resets_at_iso"), snapshot.get("generated_at"),
             _iso(_number(window.get("resets_at"))), _iso(_number(snapshot.get("generated_at_epoch"))))
    for timestamp in dates:
        if not isinstance(timestamp, str):
            continue
        try:
            reset_date = date.fromisoformat(timestamp[:10]).isoformat()
        except ValueError:
            continue
        break
    else:
        return None

    destination = Path(directory) / "history" / reset_date / f"device_{snapshot['device']['id']}.json"
    try:
        previous = json.loads(destination.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        previous = {}
    if _number(_object(previous).get("generated_at_epoch"), -math.inf) <= _number(snapshot.get("generated_at_epoch"), -math.inf):
        compact = {key: value for key, value in snapshot.items() if key not in ("hourly_buckets", "rate_limit_samples")}
        write_snapshot_file(compact, destination)
    return destination


def _latest_per_device(snapshots):
    devices = {}
    for snapshot in snapshots:
        if not _valid_snapshot(snapshot):
            continue
        device_id = snapshot["device"]["id"]
        epoch = _number(snapshot.get("generated_at_epoch"), 0)
        previous = devices.get(device_id)
        if previous is None or epoch >= _number(previous.get("generated_at_epoch"), 0):
            devices[device_id] = snapshot
    return list(devices.values())


def _active_window(snapshots, now):
    windows = [_object(snapshot.get("window")) for snapshot in snapshots]
    official_sources = ("rate_limits.secondary", "rate_limit_secondary")
    with_reset = [window for window in windows if _number(window.get("resets_at")) is not None]
    if with_reset:
        target = max(with_reset, key=lambda window: (window["resets_at"], window.get("source") in official_sources))
    else:
        target = max(windows, key=lambda window: _number(window.get("end_epoch"), -math.inf), default={})
    resets_at = _number(target.get("resets_at"))
    start = _number(target.get("start_epoch"))
    end = _number(target.get("end_epoch"), resets_at)
    elapsed = remaining = progress = 0.0
    if start is not None and end is not None:
        duration = max(0.0, end - start)
        elapsed = min(duration, max(0.0, now - start))
        remaining = max(0.0, (end - now) / _DAY_SECONDS)
        progress = elapsed / max(1.0, duration) * 100.0
    window = {
        "start_epoch": start, "end_epoch": end,
        "resets_at": resets_at,
        "resets_at_iso": target.get("resets_at_iso") or _iso(resets_at),
        "seconds_remaining": max(0, int(resets_at - now)) if resets_at is not None else 0,
        "window_minutes": _number(target.get("window_minutes"), _WEEK_MINUTES),
        "elapsed_days": round(elapsed / _DAY_SECONDS, 2), "remaining_days": round(remaining, 2),
        "progress_percent": round(progress, 2),
    }
    return window, elapsed / _DAY_SECONDS, remaining


def _matches_window(snapshot, target):
    window = _object(snapshot.get("window"))
    resets_at = target["resets_at"]
    device_reset = _number(window.get("resets_at"))
    if resets_at is not None:
        return device_reset is not None and abs(device_reset - resets_at) <= _WINDOW_TOLERANCE
    end = _number(window.get("end_epoch"))
    target_end = target["end_epoch"]
    return end is not None and target_end is not None and abs(end - target_end) <= _WINDOW_TOLERANCE


def _latest_limit(snapshots, kind):
    observations = []
    for snapshot in snapshots:
        limit = _object(_object(snapshot.get("rate_limits")).get(kind))
        used = _number(limit.get("used_percent"))
        if used is not None:
            observed = _number(limit.get("observed_at_epoch"), 0)
            observations.append((observed, float(used), limit))
    if not observations:
        return 0.0, None
    _, used, limit = max(observations, key=lambda item: item[:2])
    return max(0.0, used), _number(limit.get("resets_at"))


def _cost_spans(snapshot):
    """Use precise activity spans when there are two cumulative observations."""
    window = _object(snapshot.get("window"))
    reset = _number(window.get("resets_at"))
    start = _number(window.get("start_epoch"), -math.inf)
    end = _number(window.get("end_epoch"), math.inf)
    samples = {}
    for sample in _records(snapshot.get("rate_limit_samples")):
        ts = _number(sample.get("ts_epoch"))
        cost = _number(sample.get("cum_weighted_cost_usd"))
        sample_reset = _number(sample.get("resets_at"), reset)
        if ts is None or cost is None or not start <= ts <= end:
            continue
        if reset is None or abs(sample_reset - reset) <= _WINDOW_TOLERANCE:
            samples[ts] = (ts, cost, _number(sample.get("secondary_used_percent")))

    ordered = sorted(samples.values())
    intervals = []
    candidates = []
    for (start, cost_before, used_before), (end, cost_after, used_after) in zip(ordered, ordered[1:]):
        delta_cost = cost_after - cost_before
        if delta_cost <= 0:
            continue
        intervals.append((start, end))
        if used_before is not None and used_after is not None:
            delta_used = used_after - used_before
            if delta_used >= 1.0:
                candidates.append((start, end, delta_cost, delta_used))

    if len(ordered) < 2:
        for bucket in _records(snapshot.get("hourly_buckets")):
            epoch = _number(bucket.get("bucket_epoch"))
            if epoch is not None and _usage(bucket, "weighted_cost_usd") > 0:
                intervals.append((epoch, epoch + 3600))
    return intervals, candidates


def _has_overlap(intervals, start, end):
    return any(left <= end and right >= start for left, right in intervals)


def _calibrate(snapshots, override):
    if _number(override, 0) > 0:
        return {
            "status": "manual", "usd_per_percent": float(override), "confidence": "manual",
            "solo_intervals_used": 0, "solo_delta_percent_total": 0.0,
            "solo_delta_cost_usd_total": 0.0, "manual_override": True,
            "note": "使用手动指定的每百分点权重成本。",
        }

    spans = [_cost_spans(snapshot) for snapshot in snapshots]
    pairs = []
    for index, (_, candidates) in enumerate(spans):
        for start, end, cost, used in candidates:
            if not any(
                peer != index and _has_overlap(intervals, start - _ACTIVITY_PADDING, end + _ACTIVITY_PADDING)
                for peer, (intervals, _) in enumerate(spans)
            ):
                pairs.append((cost, used))
    if len(pairs) >= 3:
        center = median(cost / used for cost, used in pairs)
        pairs = [(cost, used) for cost, used in pairs if center * 0.25 <= cost / used <= center * 4.0]

    total_cost = sum((cost for cost, _ in pairs), 0.0)
    total_used = sum((used for _, used in pairs), 0.0)
    if total_used >= 10 and len(pairs) >= 3:
        confidence = "high"
    elif total_used >= 3:
        confidence = "medium"
    elif total_used >= 1:
        confidence = "low"
    else:
        confidence = "uncalibrated"
    return {
        "status": "calibrated" if pairs else "uncalibrated",
        "usd_per_percent": total_cost / total_used if pairs else None,
        "confidence": confidence, "solo_intervals_used": len(pairs),
        "solo_delta_percent_total": total_used, "solo_delta_cost_usd_total": total_cost,
        "manual_override": False,
        "note": "根据单设备活跃区间估算。" if pairs else "单设备活跃样本不足，按权重成本分摊官方用量。",
    }


def _device_rows(snapshots, aligned_ids, now, stale_hours, total_cost, monitored, used, calibrated):
    rows = []
    for snapshot in snapshots:
        device = snapshot["device"]
        totals = snapshot["totals"]
        id_ = device["id"]
        aligned = id_ in aligned_ids
        cost = float(_usage(totals, "weighted_cost_usd"))
        fraction = cost / total_cost if aligned and total_cost > 0 else 0.0
        points = monitored * fraction
        last_seen = _number(snapshot.get("generated_at_epoch"))
        display_name = device.get("display_name")
        if used <= 0:
            share_of_used = 0.0
        elif calibrated:
            share_of_used = points / used * 100.0
        else:
            share_of_used = fraction * 100.0
        rows.append({
            "id": id_, "device_id": id_, "display_name": display_name if isinstance(display_name, str) and display_name else id_,
            "os": device.get("os"), "arch": device.get("arch"),
            "account_fingerprint": snapshot.get("account_fingerprint"),
            "last_seen_epoch": last_seen, "last_seen_iso": snapshot.get("generated_at") or _iso(last_seen),
            "window_resets_at": _object(snapshot.get("window")).get("resets_at"),
            "window_aligned": aligned,
            "is_stale": last_seen is not None and now - last_seen > stale_hours * 3600,
            "sessions_counted": _usage(totals, "sessions_counted"),
            "events_deduped": _usage(totals, "events_deduped"),
            "weighted_cost_usd": cost, **{key: _usage(totals, key) for key in _USAGE_FIELDS},
            "share_of_monitored_percent": fraction * 100.0,
            "quota_points_used": points, "share_of_used_percent": share_of_used,
        })
    return rows


def _merge_member_rows(rows, name):
    aligned = [row for row in rows if row["window_aligned"]]
    active = aligned or rows
    newest = max(active, key=lambda row: _number(row["last_seen_epoch"], -math.inf))
    representative = min(row["device_id"] for row in rows)
    merged = {**newest, "id": representative, "device_id": representative, "display_name": name}
    for key in ("weighted_cost_usd", "quota_points_used", "share_of_used_percent", "share_of_monitored_percent",
                "events_deduped", "sessions_counted", *_USAGE_FIELDS):
        merged[key] = sum(row[key] for row in active)
    for key in ("os", "arch", "account_fingerprint"):
        if any(row[key] != merged[key] for row in active):
            merged[key] = None
    return merged


def _member_metrics(row, name, limit, warn_ratio, elapsed, remaining, now):
    used = row["quota_points_used"]
    projected = None
    if elapsed >= 0.5 and row["window_aligned"] and used > 0:
        projected = round(min(100.0, used / (elapsed / 7.0)), 2)
    status = "ok"
    if used >= limit:
        status = "exceeded"
    elif used >= limit * warn_ratio:
        status = "approaching"
    last_seen = row["last_seen_epoch"]
    return {
        **row, "member_name": name, "member_limit_percent": limit,
        "limit_utilization_percent": round(used / limit * 100.0, 2),
        "quota_remaining_to_limit": round(limit - used, 2), "limit_status": status,
        "projected_quota_points": projected,
        "will_exceed_at_current_pace": projected is not None and projected >= limit and status != "exceeded",
        "daily_budget_to_limit": round(max(0.0, limit - used) / max(remaining, 1 / 24), 2) if remaining > 0 else 0.0,
        "stale_hours_ago": round(max(0.0, (now - last_seen) / 3600.0), 1) if last_seen is not None else None,
    }


def _member_rows(rows, rules, default_limit, warn_ratio, elapsed, remaining, now):
    groups = {}
    for row in rows:
        device_id = row["device_id"]
        group = rules.get(device_id, {}).get("group_as")
        key = ("group", group) if group else ("device", device_id)
        groups.setdefault(key, []).append(row)

    members = []
    member_ids = {}
    for (kind, key), group_rows in groups.items():
        group_rules = [rules.get(row["device_id"], {}) for row in group_rows]
        limits = [_member_limit(rule["limit_percent"]) for rule in group_rules if "limit_percent" in rule]
        limit = min(limits, default=default_limit)
        if kind == "group":
            row = _merge_member_rows(group_rows, key)
            name = key
        else:
            row = group_rows[0]
            name = group_rules[0].get("display_name", row["display_name"])
        member_ids.update((device["device_id"], row["device_id"]) for device in group_rows)
        members.append(_member_metrics(row, name, limit, warn_ratio, elapsed, remaining, now))

    members.sort(key=lambda row: (-row["quota_points_used"], -row["weighted_cost_usd"], row["device_id"]))
    return members, member_ids


def _model_rows(snapshots, total_cost, monitored):
    models = {}
    for snapshot in snapshots:
        for name, usage in _object(snapshot.get("by_model")).items():
            if not isinstance(usage, dict):
                continue
            row = models.setdefault(name, {
                "model": name, "weighted_cost_usd": 0.0, "is_fallback": False,
                "matched_rule": usage.get("matched_rule"), **dict.fromkeys(_USAGE_FIELDS, 0),
            })
            row["is_fallback"] = row["is_fallback"] or usage.get("is_fallback") is True
            if row["matched_rule"] != usage.get("matched_rule"):
                row["matched_rule"] = None
            for key in ("weighted_cost_usd", *_USAGE_FIELDS):
                row[key] += _usage(usage, key)
    for row in models.values():
        fraction = row["weighted_cost_usd"] / total_cost if total_cost > 0 else 0.0
        row["quota_points_used"] = monitored * fraction
        row["share_of_cost_percent"] = 100.0 * fraction
    return sorted(models.values(), key=lambda row: (-row["weighted_cost_usd"], row["model"]))


def _timeline(snapshots, member_ids):
    hours = {}
    observations = {}
    for snapshot in snapshots:
        device_id = member_ids[snapshot["device"]["id"]]
        generated = _number(snapshot.get("generated_at_epoch"), 0)
        for bucket in _records(snapshot.get("hourly_buckets")):
            epoch = _number(bucket.get("bucket_epoch"))
            if epoch is None:
                continue
            hour = hours.setdefault(epoch, {
                "bucket_epoch": epoch, "bucket_iso": bucket.get("bucket_iso") or _iso(epoch),
                "total_cost_usd": 0.0, "by_device": {}, "secondary_used_percent": None,
            })
            cost = _usage(bucket, "weighted_cost_usd")
            hour["total_cost_usd"] += cost
            by_device = hour["by_device"]
            by_device[device_id] = by_device.get(device_id, 0.0) + cost
            end_used = _number(bucket.get("secondary_used_end"))
            used = end_used if end_used is not None else _number(bucket.get("secondary_used_start"))
            if used is not None:
                observation = (end_used is not None, generated, used)
                if epoch not in observations or observation > observations[epoch]:
                    observations[epoch] = observation
                    hour["secondary_used_percent"] = used
    return [hours[epoch] for epoch in sorted(hours)]


def _alerts(weekly, primary, mixed, devices, warn, crit):
    alerts = []
    if weekly >= crit:
        alerts.append({"level": "critical", "code": "CRIT_WEEKLY_QUOTA", "message": f"周额度已使用 {weekly:.1f}%。"})
    elif weekly >= warn:
        alerts.append({"level": "warning", "code": "HIGH_WEEKLY_QUOTA", "message": f"周额度已使用 {weekly:.1f}%。"})
    if primary >= 85:
        alerts.append({"level": "warning", "code": "HIGH_PRIMARY_QUOTA", "message": f"短窗口额度已使用 {primary:.1f}%。"})
    if mixed:
        alerts.append({"level": "warning", "code": "MIXED_ACCOUNTS", "message": "快照包含多个帐号指纹，汇总可能混合不同帐号的用量。"})
    stale = [row["display_name"] for row in devices if row["window_aligned"] and row["is_stale"]]
    if stale:
        alerts.append({"level": "info", "code": "STALE_DEVICES", "message": f"设备快照较旧（{', '.join(stale)}）。"})
    return alerts


def _member_alerts(members):
    for member in members:
        name = member["member_name"]
        used = member["quota_points_used"]
        limit = member["member_limit_percent"]
        if member["limit_status"] == "exceeded":
            yield {"level": "critical", "code": "MEMBER_QUOTA_EXCEEDED",
                   "message": f"成员 {name} 已用周额度 {used:.2f}%，达到 {limit:g}% 红线。"}
        elif member["limit_status"] == "approaching":
            yield {"level": "warning", "code": "MEMBER_QUOTA_NEAR_LIMIT",
                   "message": f"成员 {name} 已用周额度 {used:.2f}%，接近 {limit:g}% 红线。"}
        if member["will_exceed_at_current_pace"]:
            projected = member["projected_quota_points"]
            yield {"level": "info", "code": "MEMBER_PACE_WARNING",
                   "message": f"成员 {name} 按当前节奏预计本周达 {projected:.2f}%，将触及 {limit:g}% 红线。"}


def aggregate_snapshots(
    snapshots: list[dict], now_epoch: float | None = None, usd_per_percent: float | None = None,
    warn_threshold: float = 80.0, crit_threshold: float = 90.0, stale_hours: float = 24.0,
    member_limit_percent: float = 25.0, member_warn_ratio: float = 0.8, members_config: dict | None = None,
) -> dict:
    now = time.time() if now_epoch is None else now_epoch
    snapshots = _latest_per_device(snapshots)
    window, elapsed, remaining = _active_window(snapshots, now)
    aligned = [snapshot for snapshot in snapshots if _matches_window(snapshot, window)]
    aligned_ids = {snapshot["device"]["id"] for snapshot in aligned}
    secondary, _ = _latest_limit(aligned, "secondary")
    primary, primary_reset = _latest_limit(aligned, "primary")
    fingerprints = sorted({
        snapshot["account_fingerprint"] for snapshot in snapshots
        if isinstance(snapshot.get("account_fingerprint"), str) and snapshot["account_fingerprint"]
    })
    newest_plan = max(
        (snapshot for snapshot in aligned if snapshot.get("plan_type")),
        key=lambda snapshot: _number(snapshot.get("generated_at_epoch"), 0), default={},
    ).get("plan_type")
    calibration = _calibrate(aligned, usd_per_percent)
    total_cost = sum((_usage(snapshot["totals"], "weighted_cost_usd") for snapshot in aligned), 0.0)
    rate = calibration["usd_per_percent"]
    if rate is None:
        monitored = secondary if total_cost > 0 else 0.0
        residual = residual_share = None
    else:
        monitored = min(secondary, total_cost / rate) if secondary > 0 else 0.0
        residual = max(0.0, secondary - monitored)
        residual_share = residual / secondary * 100.0 if secondary > 0 else 0.0
    devices = _device_rows(snapshots, aligned_ids, now, stale_hours, total_cost, monitored, secondary, rate is not None)
    config = members_config or {}
    default_limit = _member_limit(config.get("default_limit_percent", member_limit_percent))
    if not 0 < _number(member_warn_ratio, 0) <= 1:
        raise ValueError("成员预警比例须大于 0 且不超过 1。")
    members, member_ids = _member_rows(devices, config.get("members", {}), default_limit,
                                      member_warn_ratio, elapsed, remaining, now)
    mixed = len(fingerprints) > 1

    return {
        "schema_version": "1.0", "generated_at": _iso(now), "generated_at_epoch": now,
        "window": window,
        "account": {
            "plan_type": newest_plan, "account_fingerprints": fingerprints,
            "mixed_accounts_warning": mixed, "primary_used_percent": primary,
            "primary_resets_at": primary_reset, "secondary_used_percent": secondary,
            "secondary_remaining_percent": max(0.0, 100.0 - secondary),
            "total_monitored_cost_usd": total_cost,
            "total_monitored_tokens": sum(_usage(snapshot["totals"], "total_tokens") for snapshot in aligned),
            "total_monitored_events": sum(_usage(snapshot["totals"], "events_counted") for snapshot in aligned),
            "monitored_quota_points": monitored, "residual_quota_points": residual,
            "residual_share_of_used_percent": residual_share,
            "member_limit_percent": round(default_limit, 2),
            "members_exceeded_count": sum(member["limit_status"] == "exceeded" for member in members),
            "members_approaching_count": sum(member["limit_status"] == "approaching" for member in members),
            "members_projected_exceed_count": sum(member["will_exceed_at_current_pace"] for member in members),
        },
        "calibration": calibration,
        "alerts": [*_alerts(secondary, primary, mixed, devices, warn_threshold, crit_threshold), *_member_alerts(members)],
        "devices": members, "models": _model_rows(aligned, total_cost, monitored),
        "timeline": _timeline(aligned, member_ids),
    }


def _member_status(member):
    if not member["window_aligned"]:
        return "⚪", "跨周快照"
    if member["limit_status"] == "exceeded":
        return "🔴", "已达红线"
    if member["limit_status"] == "approaching":
        return "🟠", "接近红线"
    if member["will_exceed_at_current_pace"]:
        return "🟡", "按当前节奏将触线"
    return "🟢", "红线内"


def format_brief_report(summary: dict) -> str:
    account = summary["account"]
    progress = summary["window"]["progress_percent"]
    lines = [
        "Codex 周额度群报",
        f"帐号已用 {account['secondary_used_percent']:g}% · 本周进度 {progress:g}% · 默认成员红线 {account['member_limit_percent']:g}%",
    ]
    for member in summary["devices"]:
        icon, status = _member_status(member)
        name = " ".join(member["member_name"].split())
        used = member["quota_points_used"]
        limit = member["member_limit_percent"]
        projection = member["projected_quota_points"]
        pace = f" · 预计 {projection:g}%" if projection is not None else ""
        lines.append(f"{icon} {name} {used:.2f}% / {limit:g}% · {status}{pace}")
    if not summary["devices"]:
        lines.append("⚪ 暂无成员快照")
    return "\n".join(lines)


def format_text_report(summary: dict) -> str:
    account = summary["account"]
    weekly = account["secondary_used_percent"]
    filled = round(min(100.0, max(0.0, weekly)) / 5)
    bar = "#" * filled + "-" * (20 - filled)
    window = summary["window"]
    days, remaining = divmod(window["seconds_remaining"], 86400)
    hours, remaining = divmod(remaining, 3600)
    wait = f"{days}天 {hours}小时 {remaining // 60}分钟" if window["resets_at"] is not None else "未知"
    calibration = summary["calibration"]
    rate = calibration["usd_per_percent"]
    residual = account["residual_quota_points"]
    calibration_text = calibration["note"] if rate is None else f"${rate:.4f}/百分点（{calibration['confidence']}）"
    residual_text = "未知" if residual is None else f"{residual:.2f} 点（占已用 {account['residual_share_of_used_percent']:.1f}%）"
    lines = [
        "Codex 成员周额度报告", f"周额度 [{bar}] {weekly:.1f}% 已用  |  距重置 {wait}",
        f"本周进度 {window['progress_percent']:g}%  |  默认成员红线 {account['member_limit_percent']:g}%",
        "成员 | 已用周额度 / 红线 | 状态 | 预计周末用量 | 日均剩余预算",
    ]
    for member in summary["devices"]:
        icon, status = _member_status(member)
        projection = member["projected_quota_points"]
        pace = f"{projection:.2f}%" if projection is not None else "—"
        if member["will_exceed_at_current_pace"]:
            pace += "（将触线）"
        if member["window_aligned"]:
            usage = f"{member['quota_points_used']:.2f}% / {member['member_limit_percent']:g}%"
            budget = f"{member['daily_budget_to_limit']:.2f} 点/天"
        else:
            usage = budget = "—"
        lines.append(f"{member['member_name']} | {usage} | {icon} {status} | {pace} | {budget}")
    if not summary["devices"]:
        lines.append("暂无成员快照")
    lines.extend([
        "",
        f"短窗口 {account['primary_used_percent']:.1f}% 已用  |  权重成本 ${account['total_monitored_cost_usd']:.2f}",
        f"校准 {calibration_text}  |  未监控残差 {residual_text}", "",
        "设备 | 权重成本 | 监控内占比 | 归因点数 | 已用占比 | 状态",
    ])
    for device in summary["devices"]:
        status = "已对齐"
        if not device["window_aligned"]:
            status = "窗口不匹配"
        elif device["is_stale"]:
            status = "快照较旧"
        lines.append(
            f"{device['display_name']} | ${device['weighted_cost_usd']:.2f} | "
            f"{device['share_of_monitored_percent']:.1f}% | {device['quota_points_used']:.2f} | "
            f"{device['share_of_used_percent']:.1f}% | {status}"
        )
    if not summary["devices"]:
        lines.append("暂无设备快照")
    lines.extend(["", "模型 | 权重成本 | 成本占比 | 归因点数"])
    for model in summary["models"]:
        lines.append(
            f"{model['model']} | ${model['weighted_cost_usd']:.2f} | "
            f"{model['share_of_cost_percent']:.1f}% | {model['quota_points_used']:.2f}"
        )
    if not summary["models"]:
        lines.append("暂无模型用量")
    if summary["alerts"]:
        lines.extend(["", "提醒"])
        lines.extend(f"[{alert['level']}] {alert['code']} {alert['message']}" for alert in summary["alerts"])
    return "\n".join(lines)
