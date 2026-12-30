"""Render a self-contained Codex quota dashboard."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from html import escape
from pathlib import Path


_DEFAULT_TITLE = "Codex 成员周额度监控看板"


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat().replace("+00:00", "Z")


def build_demo_summary() -> dict:
    """Return a fresh example with calibrated attribution and concurrent usage."""
    start = 1798502400
    end = start + 7 * 24 * 3600
    generated = start + int(4.5 * 86400)
    limit = 25.0
    device_specs = [
        ("lin-win-desktop", "林工-Win台式机", "Windows", "x86_64", 27.4, 1200000, 3800000, 180000, 142, 8, 300),
        ("chen-win-workstation", "陈工-Win工作站", "Windows", "x86_64", 22.6, 600000, 1800000, 120000, 72, 5, 720),
        ("wang-mac-main", "王工-Mac主力", "Darwin", "arm64", 16.4, 300000, 900000, 90000, 40, 4, 1100),
        ("zhou-win-laptop", "周工-Win笔记本", "Windows", "x86_64", 6.6, 120000, 320000, 60000, 26, 3, 1260),
    ]
    model_specs = [
        ("gpt-6.2-sol", 31.20, 1550000, 4900000, 250000, 180, False),
        ("gpt-5.4", 12.85, 620000, 1720000, 160000, 92, False),
        ("custom-preview", 1.575, 50000, 200000, 40000, 8, True),
    ]
    elapsed_days, remaining_days = 4.5, 2.5
    observed = 78.0
    coefficient = 0.625
    monitored = sum(spec[4] for spec in device_specs)
    cost = monitored * coefficient

    def usage(weighted_cost, uncached, cached, output, events):
        return {
            "weighted_cost_usd": weighted_cost,
            "quota_points_used": round(weighted_cost / coefficient, 2),
            "events_counted": events,
            "total_tokens": uncached + cached + output,
            "uncached_input_tokens": uncached,
            "cached_input_tokens": cached,
            "output_tokens": output,
        }

    devices = []
    for ident, name, os, arch, quota, uncached, cached, output, events, sessions, age in device_specs:
        weighted_cost = quota * coefficient
        projected = quota * 7 / elapsed_days
        remaining = max(0.0, limit - quota)
        devices.append({
            "id": ident,
            "display_name": name,
            "member_name": name,
            "member_limit_percent": limit,
            "limit_utilization_percent": round(quota / limit * 100, 2),
            "quota_remaining_to_limit": round(limit - quota, 2),
            "limit_status": "exceeded" if quota >= limit else "approaching" if quota >= 0.8 * limit else "ok",
            "projected_quota_points": projected,
            "will_exceed_at_current_pace": quota < limit < projected,
            "daily_budget_to_limit": remaining / remaining_days,
            "stale_hours_ago": age / 3600,
            "os": os,
            "arch": arch,
            "last_seen_epoch": generated - age,
            "last_seen_iso": _iso(generated - age),
            "is_stale": False,
            "window_aligned": True,
            "share_of_monitored_percent": round(weighted_cost / cost * 100, 2),
            "share_of_used_percent": round(weighted_cost / coefficient / observed * 100, 2),
            "sessions_counted": sessions,
            "by_model": {},
            **usage(weighted_cost, uncached, cached, output, events),
        })

    models = [
        {
            "model": name,
            "share_of_cost_percent": round(weighted_cost / cost * 100, 2),
            "is_fallback": fallback,
            **usage(weighted_cost, uncached, cached, output, events),
        }
        for name, weighted_cost, uncached, cached, output, events, fallback in model_specs
    ]

    hourly_costs = [
        (1.125, 0, 0, 0), (1, 2.125, 0, 0), (2, 0, 1.25, 0), (2.125, 2.25, 0, 0),
        (0, 1.125, 1.5, 0.5), (1.375, 0, 0, 1), (2.5, 2.5, 1.75, 0),
        (1.875, 1.5, 0, 0.625), (1, 0, 2.375, 0), (1.5, 1.125, 1.875, 1),
        (1.625, 2.5, 1.5, 0), (1, 1, 0, 1), (0, 0, 0, 0),
    ]
    elapsed_hours = [2, 10, 16, 25, 34, 40, 51, 63, 76, 84, 91, 103, 108]
    quota_samples = [2, 7, 12, 19, 25, 29, 41, 48, 54, 64, 73, 77, 78]
    timeline = []
    for index, (hour, official) in enumerate(zip(hourly_costs, quota_samples)):
        epoch = start + elapsed_hours[index] * 3600
        timeline.append({
            "bucket_epoch": epoch,
            "bucket_iso": _iso(epoch),
            "total_cost_usd": round(sum(hour), 5),
            "by_device": {
                device["id"]: value for device, value in zip(devices, hour) if value
            },
            "secondary_used_percent": official,
        })

    return {
        "schema_version": "1.0",
        "is_demo": True,
        "generated_at": _iso(generated),
        "generated_at_epoch": generated,
        "window": {
            "start_epoch": start,
            "end_epoch": end,
            "resets_at": end,
            "resets_at_iso": _iso(end),
            "seconds_remaining": end - generated,
            "window_minutes": 10080,
            "elapsed_days": elapsed_days,
            "remaining_days": remaining_days,
            "progress_percent": elapsed_days / 7 * 100,
        },
        "account": {
            "plan_type": "plus",
            "member_limit_percent": limit,
            "members_exceeded_count": 1,
            "members_approaching_count": 1,
            "members_projected_exceed_count": 2,
            "account_fingerprints": ["sha256:9f8e7d6c5b4a"],
            "mixed_accounts_warning": False,
            "primary_used_percent": 42.0,
            "primary_resets_at": generated + 3900,
            "secondary_used_percent": observed,
            "secondary_remaining_percent": 100 - observed,
            "total_monitored_cost_usd": cost,
            "total_monitored_tokens": sum(device["total_tokens"] for device in devices),
            "total_monitored_events": sum(device["events_counted"] for device in devices),
            "monitored_quota_points": round(monitored, 2),
            "residual_quota_points": round(observed - monitored, 2),
            "residual_share_of_used_percent": round((observed - monitored) / observed * 100, 2),
        },
        "calibration": {
            "status": "calibrated",
            "usd_per_percent": coefficient,
            "confidence": "high",
            "solo_intervals_used": 6,
            "solo_delta_percent_total": 14.0,
            "solo_delta_cost_usd_total": 8.75,
            "manual_override": False,
            "note": "基于 6 段单机独跑窗口拟合，累计官方周额度增量为 14.0%。",
        },
        "alerts": [
            {"level": "critical", "code": "MEMBER_QUOTA_EXCEEDED", "message": "林工-Win台式机 27.4%，超过成员红线 2.4 个百分点。"},
            {"level": "warning", "code": "MEMBER_QUOTA_NEAR_LIMIT", "message": "陈工-Win工作站 22.6%，距离成员红线还有 2.4 个百分点。"},
            {"level": "warning", "code": "MEMBER_PACE_WARNING", "message": "王工-Mac主力 16.4%，按当前节奏预计达到 25.5%。"},
            {
                "level": "info",
                "code": "MODEL_PRICE_FALLBACK",
                "message": "示例中有 1 个模型使用回退价格，详见模型明细。",
            },
        ],
        "devices": devices,
        "models": models,
        "timeline": timeline,
    }


_BASE_CSS = """
:root {
  color-scheme: light dark;
  --cqm-page-default: #f1f5f8;
  --cqm-text-default: #10253a;
  --cqm-card-default: #fff;
  --cqm-border-default: #d6e0e8;
  --cqm-surface: var(--card, var(--cqm-card-default));
  --cqm-line: var(--border, var(--cqm-border-default));
  --cqm-ink: var(--foreground, var(--cqm-text-default));
  --cqm-muted: color-mix(in srgb, var(--cqm-ink) 70%, transparent);
  --cqm-accent: #087f72;
  --cqm-accent-ink: #08675f;
  --cqm-accent-bg: #e2f5f0;
  --cqm-series-a: #0d8777;
  --cqm-series-b: #4266c5;
  --cqm-series-c: #8055ae;
  --cqm-residual: #b56a19;
  --cqm-unknown: #8799aa;
  --cqm-remaining: #dfe7ef;
  --cqm-solo: #08675f;
}
@media (prefers-color-scheme: dark) {
  :root {
    --cqm-page-default: #101a25;
    --cqm-text-default: #eff5fb;
    --cqm-card-default: #172536;
    --cqm-border-default: #34475b;
    --cqm-accent-ink: #68d9c4;
    --cqm-accent-bg: #173e3d;
    --cqm-series-a: #44bda7;
    --cqm-series-b: #7597f1;
    --cqm-series-c: #ad85de;
    --cqm-residual: #e1a05d;
    --cqm-unknown: #8c9fb1;
    --cqm-remaining: #34475b;
    --cqm-solo: #68d9c4;
  }
}
*, *::before, *::after { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--background, var(--cqm-page-default));
  color: var(--cqm-ink);
  font: 14px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif;
}
button, input { font: inherit; }
button, .cqm-button {
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  color: inherit; background: var(--cqm-surface); border: 1px solid var(--cqm-line);
  border-radius: 8px; padding: 8px 13px; font-weight: 650; cursor: pointer;
  text-decoration: none;
}
button:hover, .cqm-button:hover { border-color: var(--cqm-accent); }
button:disabled { opacity: .6; cursor: wait; }
:focus-visible { outline: 2px solid var(--cqm-series-b); outline-offset: 3px; }
[hidden] { display: none !important; }
h1, h2, h3, p { margin: 0; }
h2 { font-size: 19px; line-height: 1.3; }
h3 { font-size: 15px; line-height: 1.4; }
.cqm-page { padding: clamp(12px, 2.2vw, 28px); }
.cqm-panel {
  background: var(--cqm-surface); border: 1px solid var(--cqm-line);
  border-radius: 13px; min-width: 0; padding: clamp(13px, 1.8vw, 21px);
}
.cqm-muted { color: var(--cqm-muted); }
.cqm-number { font-variant-numeric: tabular-nums; }
.cqm-badge {
  display: inline-flex; align-items: center; gap: 5px; width: fit-content;
  border: 1px solid var(--cqm-line); border-radius: 999px;
  padding: 2px 8px; font-size: 11px; line-height: 1.6; font-weight: 700;
}
.cqm-chip {
  background: color-mix(in srgb, var(--cqm-accent) 13%, var(--cqm-surface));
  border-color: color-mix(in srgb, var(--cqm-accent) 38%, var(--cqm-line));
}
.cqm-bar { display: flex; height: 12px; border-radius: 5px; overflow: hidden; background: var(--cqm-remaining); }
.cqm-bar span { height: 100%; }
.cqm-key { display: inline-block; flex: 0 0 9px; width: 9px; height: 9px; border-radius: 2px; }
.cqm-code { font: .94em/1.5 ui-monospace, SFMono-Regular, Consolas, monospace; }
.cqm-scroll { overflow-x: auto; }
.cqm-empty { padding: 18px 0; color: var(--cqm-muted); }
.cqm-member-track {
  position: relative; padding-top: 22px; min-width: 0; --cqm-member-line: #b91c1c;
}
.cqm-member-rail { height: 12px; border-radius: 4px; background: var(--cqm-remaining); overflow: hidden; }
.cqm-member-fill { height: 100%; border-radius: 4px; }
.cqm-red-marker {
  position: absolute; inset-block: 18px -4px; left: var(--cqm-red-position);
  border-left: 2px dashed var(--cqm-member-line); transform: translateX(-50%);
}
.cqm-red-label {
  position: absolute; top: 0; left: clamp(36px, var(--cqm-red-position), calc(100% - 36px));
  transform: translateX(-50%); white-space: nowrap; font-size: 10px; line-height: 1.4;
  font-weight: 750; color: var(--cqm-member-line); padding: 0 5px;
  border: 1px solid color-mix(in srgb, var(--cqm-member-line) 40%, transparent);
  border-radius: 999px;
}
.cqm-member-badge { background: color-mix(in srgb, var(--cqm-status-color) 9%, var(--cqm-surface)); }
[data-member-status="exceeded"] { --cqm-status-color: #b91c1c; }
[data-member-status="approaching"] { --cqm-status-color: #a84a15; }
[data-member-status="pace"] { --cqm-status-color: #8a590d; }
[data-member-status="ok"] { --cqm-status-color: var(--cqm-accent-ink); }
[data-member-status="unknown"] { --cqm-status-color: var(--cqm-muted); }
.cqm-member-badge[data-member-status] {
  color: var(--cqm-status-color);
  border-color: color-mix(in srgb, var(--cqm-status-color) 38%, var(--cqm-line));
}
@media (prefers-color-scheme: dark) {
  .cqm-member-track { --cqm-member-line: #ff9292; }
  [data-member-status="exceeded"] { --cqm-status-color: #ff9191; }
  [data-member-status="approaching"] { --cqm-status-color: #ffab7c; }
  [data-member-status="pace"] { --cqm-status-color: #ffc471; }
}

"""

_SHARED_JS = """
const get = (id) => document.getElementById(id);
const records = (items) => Array.isArray(items)
  ? items.filter((item) => item && typeof item === "object") : [];
const number = (value) => typeof value === "number" && Number.isFinite(value) ? value : null;
const percent = (value) => value == null ? "—" : value.toFixed(1) + "%";
const points = (value) => value == null ? "—" : "+" + value.toFixed(2) + "%";
const bounded = (value) => Math.max(0, Math.min(100, value));
const palette = [
  "var(--cqm-series-a)", "var(--cqm-series-b)", "var(--cqm-series-c)",
  "#23869d", "#bb5480", "#776ab2", "#52823f", "#797452"
];
const deviceColor = (index) => palette[index % palette.length];
const element = (tag, value, className) => {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
};
const key = (color) => {
  const node = element("span", null, "cqm-key");
  node.style.background = color;
  node.setAttribute("aria-hidden", "true");
  return node;
};
const label = (name, color) => {
  const node = element("span", null, "cqm-labeled-key");
  node.append(key(color), element("span", name));
  return node;
};
const memberName = (member) => String(member.member_name || member.display_name || member.id || "未命名成员");
const residualName = "未监控残差 · Web / 手机 App";

function quotaParts(summary) {
  const account = summary.account || {};
  const used = number(account.secondary_used_percent);
  const residual = number(account.residual_quota_points);
  const parts = records(summary.devices).map((device, index) => ({
    name: memberName(device), color: deviceColor(index),
    points: number(device.quota_points_used), share: number(device.share_of_used_percent)
  }));
  if (residual !== null) {
    parts.push({
      name: residualName, color: "var(--cqm-residual)", points: residual,
      share: number(account.residual_share_of_used_percent)
    });
  }
  const attributed = parts.reduce((sum, part) => sum + Math.max(0, part.points || 0), 0);
  const unattributed = used === null ? 0 : bounded(used) - attributed;
  if (unattributed > 0.05) {
    parts.push({
      name: "待归因额度", color: "var(--cqm-unknown)", points: unattributed, share: null
    });
  }
  const total = parts.reduce((sum, part) => sum + Math.max(0, part.points || 0), 0);
  for (const part of parts) {
    if (part.share === null && used > 0 && part.points !== null) {
      part.share = part.points / used * 100;
    }
    part.width = total > 0 && used !== null ? Math.max(0, part.points || 0) / total * bounded(used) : 0;
  }
  return {used, parts, residual, total};
}

function drawBar(target, segments, description) {
  target.replaceChildren();
  target.setAttribute("role", "img");
  target.setAttribute("aria-label", description);
  for (const segment of segments.filter((item) => item.width > 0)) {
    const piece = element("span");
    piece.style.width = bounded(segment.width) + "%";
    piece.style.background = segment.color;
    piece.title = segment.name + " · " + percent(segment.points);
    target.append(piece);
  }
}

function weeklyBar(target, attribution) {
  const remaining = attribution.used === null ? null : 100 - bounded(attribution.used);
  const segments = attribution.parts.concat({
    name: "剩余额度", points: remaining, width: remaining || 0, color: "var(--cqm-remaining)"
  });
  const description = attribution.used === null ? "周额度数据缺失" : segments
    .filter((segment) => segment.points !== null)
    .map((segment) => segment.name + " " + percent(segment.points)).join("，");
  drawBar(target, segments, description);
}
const defaultMemberLimit = (account) => number(account?.member_limit_percent) ?? 25;
const limitText = (value) => Number(value.toFixed(1)) + "%";
const memberStates = {
  exceeded: {label: "超限", icon: "🔴"},
  approaching: {label: "逼近红线", icon: "🟠"},
  pace: {label: "节奏预警", icon: "🟡"},
  ok: {label: "安全", icon: "🟢"},
  unknown: {label: "待同步", icon: "⚪"}
};

function getMemberHeat(usedPct, limitPct) {
  const ratio = Math.max(0, usedPct / Math.max(1, limitPct));
  if (ratio >= 1) return {
    hue: "#b91c1c",
    gradient: "linear-gradient(90deg, #f97316 0%, #ef4444 50%, #b91c1c 100%)"
  };

  const stops = [
    [0, "#0d9488"], [0.24, "#10b981"], [0.45, "#14b8a6"], [0.59, "#eab308"],
    [0.72, "#f59e0b"], [0.86, "#f97316"], [0.99, "#ef4444"], [1, "#ef4444"]
  ];
  const index = stops.findIndex(([position]) => position > ratio);
  const [start, from] = stops[index - 1];
  const [end, to] = stops[index];
  const progress = (ratio - start) / (end - start);
  const rgb = [1, 3, 5].map((offset) => {
    const a = parseInt(from.slice(offset, offset + 2), 16);
    const b = parseInt(to.slice(offset, offset + 2), 16);
    return Math.round(a + (b - a) * progress);
  });
  const hue = "rgb(" + rgb.join(", ") + ")";
  return {hue, gradient: "linear-gradient(90deg, #0d9488 0%, " + hue + " 100%)"};
}

function memberPlan(member, accountLimit, override, elapsed, remainingDays, accountUsed) {
  const limit = override ?? number(member.member_limit_percent) ?? accountLimit;
  const used = number(member.quota_points_used);
  const inferredProjection = used > 0 && elapsed >= 0.5 && remainingDays !== null && member.window_aligned !== false
    ? Math.min(100, used * (elapsed + remainingDays) / elapsed) : null;
  const projected = member.projected_quota_points === undefined ? inferredProjection : number(member.projected_quota_points);
  const rawStatus = member.limit_status;
  const hasStatus = ["ok", "approaching", "exceeded"].includes(rawStatus);
  const remaining = used === null ? null : Math.max(0, limit - used);
  const pace = used !== null && used < limit && (override === null && typeof member.will_exceed_at_current_pace === "boolean"
    ? member.will_exceed_at_current_pace : projected !== null && projected >= limit);
  const status = used === null ? "unknown"
    : override === null && hasStatus ? rawStatus
    : used >= limit ? "exceeded" : used >= limit * 0.8 ? "approaching" : "ok";
  const state = status === "ok" && pace ? "pace" : status;
  const badge = state === "exceeded" ? "超限 +" + percent(Math.max(0, used - limit)) : memberStates[state].label;
  return {
    member, used, limit, projected, state, badge,
    share: number(member.share_of_used_percent) ?? (used !== null && accountUsed > 0 ? used / accountUsed * 100 : null),
    remaining: override === null ? number(member.quota_remaining_to_limit) ?? remaining : remaining,
    daily: (override === null ? number(member.daily_budget_to_limit) : null)
      ?? (remaining !== null && remainingDays > 0 ? remaining / remainingDays : null),
    pace
  };
}

function memberTrack(plan, maxUsed) {
  const trackMax = Math.max(35, plan.limit * 1.4, maxUsed + 4);
  const track = element("div", null, "cqm-member-track");
  track.style.setProperty("--cqm-red-position", plan.limit / trackMax * 100 + "%");
  const rail = element("div", null, "cqm-member-rail");
  const fill = element("div", null, "cqm-member-fill");
  fill.style.width = bounded((plan.used ?? 0) / trackMax * 100) + "%";
  fill.style.background = getMemberHeat(plan.used ?? 0, plan.limit).gradient;
  rail.append(fill);
  const marker = element("span", null, "cqm-red-marker");
  marker.setAttribute("data-member-red-line", "");
  const caption = element("span", limitText(plan.limit) + " 红线", "cqm-red-label");
  track.append(rail, marker, caption);
  track.setAttribute("role", "img");
  track.setAttribute("aria-label", "占总周额度 " + percent(plan.used) + "，" + limitText(plan.limit) + " 警告线");
  return track;
}

function memberBadge(plan) {
  const badge = element("span", plan.badge, "cqm-badge cqm-member-badge");
  badge.dataset.memberStatus = plan.state;
  return badge;
}

"""

_DASHBOARD_CSS = """
.cqm-header { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin-bottom: 18px; }
.cqm-identity { display: flex; gap: 13px; align-items: center; }
.cqm-mark { display: grid; place-items: center; width: 43px; height: 43px; flex: 0 0 43px; border-radius: 11px; background: #0c695f; color: white; }
.cqm-mark svg { width: 24px; height: 24px; }
.cqm-header h1 { font-size: clamp(20px, 3vw, 32px); letter-spacing: -.035em; line-height: 1.2; overflow-wrap: anywhere; }
.cqm-heading, .cqm-actions, .cqm-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cqm-meta { margin-top: 6px; font-size: 12px; }
.cqm-source-message { margin: -5px 0 12px; color: var(--cqm-muted); overflow-wrap: anywhere; }
.cqm-alerts { display: grid; gap: 7px; margin-bottom: 13px; }
.cqm-alerts:empty, .cqm-source-message:empty { display: none; }
.cqm-alert {
  --cqm-alert-tone: var(--cqm-series-b);
  display: flex; align-items: baseline; gap: 9px; overflow-wrap: anywhere;
  padding: 8px 12px; border-radius: 8px; border: 1px solid color-mix(in srgb, var(--cqm-alert-tone) 45%, var(--cqm-line));
  background: color-mix(in srgb, var(--cqm-alert-tone) 12%, var(--cqm-surface));
}
.cqm-alert.warning { --cqm-alert-tone: var(--cqm-residual); }
.cqm-alert.critical { --cqm-alert-tone: #d24e55; }
.cqm-alert strong { flex-shrink: 0; }
.cqm-kpis { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: 12px; }
.cqm-kpi { display: grid; align-content: start; gap: 8px; }
.cqm-kpi:first-child { border-top: 3px solid var(--cqm-accent); padding-top: calc(clamp(13px, 1.8vw, 21px) - 2px); }
.cqm-kpi h2 { font-size: 13px; font-weight: 750; }
.cqm-kpi-value { font-size: clamp(27px, 4vw, 44px); font-weight: 770; line-height: 1.1; letter-spacing: -.065em; white-space: nowrap; }
.cqm-kpi-value small { font-size: 12px; margin-left: .5em; letter-spacing: 0; }
.cqm-kpi p { font-size: 12px; }
.cqm-kpi .cqm-bar { margin: 2px 0; }
.cqm-kpi-note { overflow-wrap: anywhere; }
.cqm-sections { display: grid; grid-template-columns: minmax(0,1fr); gap: 12px; margin-top: 12px; }
.cqm-overview { display: grid; grid-template-columns: minmax(230px,.85fr) minmax(0,1.15fr); gap: 16px; }
.cqm-donut-layout { display: grid; grid-template-columns: minmax(95px, 150px) minmax(0,1fr); align-items: center; gap: 8px; }
.cqm-members { margin-top: 12px; border-top: 3px solid var(--cqm-accent); }
.cqm-member-controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.cqm-limit-control { display: flex; align-items: center; gap: 6px; font-size: 12px; }
.cqm-limit-control input {
  width: 65px; border: 1px solid var(--cqm-line); color: inherit;
  background: var(--cqm-surface); border-radius: 6px; padding: 5px;
}
.cqm-member-rows { display: grid; gap: 8px; }
.cqm-member {
  display: grid; grid-template-columns: minmax(175px, .65fr) minmax(0, 1.35fr);
  gap: 7px 18px; align-items: center; padding: 10px 11px;
  border: 1px solid var(--cqm-line); border-left: 3px solid var(--cqm-row-hue, var(--cqm-line)); border-radius: 8px;
}
.cqm-member[data-member-status="exceeded"] {
  border-left-color: #ef4444; background: rgba(239, 68, 68, 0.09);
}
.cqm-member-head, .cqm-member-metric, .cqm-inline-metrics { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 8px; }
.cqm-member-head { align-items: center; }
.cqm-member-head h3 { overflow-wrap: anywhere; font-size: 14px; }
.cqm-heartbeat { display: inline-flex; gap: 5px; align-items: center; color: var(--cqm-muted); font-size: 11px; }
.cqm-heartbeat .cqm-key { width: 6px; height: 6px; flex-basis: 6px; border-radius: 50%; }
.cqm-member-number { font-size: clamp(21px, 3vw, 33px); line-height: 1.1; letter-spacing: -.05em; }
.cqm-member[data-member-status="exceeded"] .cqm-member-number { color: var(--cqm-status-color); }
.cqm-member-context, .cqm-member-footer, .cqm-member-pace { font-size: 11px; color: var(--cqm-muted); }
.cqm-member-pace { margin-top: 5px; }
.cqm-member[data-member-status="pace"] .cqm-member-pace { color: var(--cqm-status-color); }
.cqm-member-footer { grid-column: 1 / -1; }
.cqm-health { font-size: clamp(15px, 2.2vw, 22px); font-weight: 760; }
.cqm-health[data-member-status] { color: var(--cqm-status-color); }
.cqm-details > summary { cursor: pointer; font-weight: 740; }
.cqm-details[open] > summary { margin-bottom: 13px; }
.cqm-details h3 { margin: 12px 0 4px; }
.cqm-copy-status { margin-top: 7px; color: var(--cqm-muted); font-size: 12px; }
.cqm-copy-status:empty { display: none; }
.cqm-copy-fallback {
  display: block; width: 100%; min-width: 0; margin-top: 7px; min-height: 100px;
  color: inherit; background: var(--cqm-surface); border: 1px solid var(--cqm-line); border-radius: 6px;
}
.cqm-section-heading { display: flex; justify-content: space-between; align-items: baseline; gap: 7px 18px; flex-wrap: wrap; margin-bottom: 13px; }
.cqm-section-heading p { font-size: 12px; }
.cqm-donut { display: block; width: min(100%, 238px); margin: 0 auto 10px; }
.cqm-donut circle[data-slice] { cursor: help; }
.cqm-donut circle[data-slice]:hover, .cqm-donut circle[data-slice]:focus { stroke-width: 4.8; outline: none; }
.cqm-donut-main { font-size: 11px; font-weight: 760; letter-spacing: -.5px; fill: var(--cqm-ink); }
.cqm-donut-sub { font-size: 4.4px; fill: var(--cqm-muted); }
.cqm-chart-note { min-height: 1.55em; color: var(--cqm-muted); font-size: 12px; overflow-wrap: anywhere; text-align: center; }
.cqm-legend { display: grid; gap: 5px; margin-top: 7px; }
.cqm-legend-row, .cqm-labeled-key { display: flex; gap: 7px; align-items: center; min-width: 0; }
.cqm-legend-row { justify-content: space-between; }
.cqm-labeled-key { overflow-wrap: anywhere; }
.cqm-legend-row strong { flex-shrink: 0; }
.cqm-table { border-collapse: collapse; width: 100%; text-align: left; font-variant-numeric: tabular-nums; }
.cqm-table th { font-size: 11px; color: var(--cqm-muted); font-weight: 680; }
.cqm-table td, .cqm-table th { padding: 9px; border-bottom: 1px solid var(--cqm-line); vertical-align: top; }
.cqm-table th:first-child, .cqm-table td:first-child { padding-left: 2px; }
.cqm-table th:last-child, .cqm-table td:last-child { padding-right: 2px; }
.cqm-table tbody tr:last-child td { border-bottom: 0; }
.cqm-table .cqm-name { font-weight: 720; overflow-wrap: anywhere; }
.cqm-table .cqm-subrow { display: block; margin-top: 3px; font-size: 11px; color: var(--cqm-muted); }
.cqm-table .cqm-badge { margin-top: 4px; }
.cqm-nowrap { white-space: nowrap; }
.cqm-status { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
.cqm-status .cqm-key { border-radius: 50%; width: 7px; height: 7px; flex-basis: 7px; }
.cqm-model-layout { display: grid; grid-template-columns: minmax(160px, 1fr) minmax(0, 2.3fr); gap: 18px; }
.cqm-model-bars { display: grid; align-content: start; gap: 11px; min-width: 0; }
.cqm-model-bars .cqm-bar { height: 7px; margin-top: 4px; }
.cqm-chart { display: block; width: 100%; min-width: 535px; }
.cqm-chart text { fill: var(--cqm-muted); font: 11px system-ui, sans-serif; }
.cqm-chart [data-bucket]:focus { outline: none; stroke: var(--cqm-ink); stroke-dasharray: 3 2; }
.cqm-timeline-legend { display: flex; flex-wrap: wrap; gap: 6px 15px; margin-top: 7px; font-size: 12px; }
.cqm-footnote { font-size: 12px; color: var(--cqm-muted); margin-top: 7px; }
@media (max-width: 1120px) {
  .cqm-legend { grid-template-columns: repeat(auto-fit, minmax(min(100%, 210px), 1fr)); }
}
@media (max-width: 880px) {
  .cqm-kpis { grid-template-columns: repeat(2, minmax(0,1fr)); }
}
@media (max-width: 700px) {
  .cqm-overview { grid-template-columns: minmax(0,1fr); }
}
@media (max-width: 560px) {
  .cqm-member { grid-template-columns: minmax(0,1fr); }
  .cqm-member-controls { margin-top: 4px; }
  .cqm-model-layout { grid-template-columns: minmax(0,1fr); }
  .cqm-device-table { min-width: 575px; }
  .cqm-model-table { min-width: 385px; }
}
"""

_DASHBOARD_BODY = """
<main class="cqm-page">
  <header class="cqm-header">
    <div class="cqm-identity">
      <span class="cqm-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18h16M6 14l4-5 4 3 4-7"/><path d="M15 5h3v3"/></svg></span>
      <div>
        <div class="cqm-heading"><h1>__TITLE__</h1><span id="plan" class="cqm-badge cqm-chip" hidden></span></div>
        <p class="cqm-meta"><span id="source" class="cqm-badge" hidden></span><span id="timestamp" class="cqm-muted">等待读取数据</span></p>
      </div>
    </div>
    <div class="cqm-actions">
      <button type="button" id="refresh" hidden>刷新 API 数据</button>
      <button type="button" id="pick">打开本地 JSON</button>
      <input type="file" id="file" aria-label="选择本地 summary.json" accept=".json,application/json" hidden>
    </div>
  </header>
  <p id="message" class="cqm-source-message" role="status"></p>
  <noscript><p class="cqm-panel">启用 JavaScript 以查看图表并读取本地 JSON。</p></noscript>
  <div class="cqm-kpis">
    <section class="cqm-panel cqm-kpi">
      <h2>账号本周总消耗</h2>
      <div class="cqm-kpi-value cqm-number" id="weekly-used">—</div>
      <div class="cqm-bar" id="weekly-bar"></div>
      <p class="cqm-muted" id="weekly-reset">重置倒计时 —</p>
      <p class="cqm-muted" id="week-progress">本周进度 —</p>
    </section>
    <section class="cqm-panel cqm-kpi">
      <h2>红线健康度</h2>
      <div id="member-health" class="cqm-number cqm-health" aria-live="polite">—</div>
      <p id="member-health-note" class="cqm-muted"></p>
    </section>
    <section class="cqm-panel cqm-kpi">
      <h2>单成员警戒红线</h2>
      <div class="cqm-kpi-value cqm-number" id="member-limit-kpi">25%</div>
      <p class="cqm-muted">以账号总周额度为基准，可在成员区试调</p>
    </section>
    <section class="cqm-panel cqm-kpi">
      <h2>未统计端残差（Web / App）</h2>
      <div class="cqm-kpi-value cqm-number" id="residual">—</div>
      <p id="residual-share" class="cqm-muted">占已用 —</p>
      <span id="calibration" class="cqm-badge cqm-chip"></span>
    </section>
  </div>
  <section class="cqm-panel cqm-members" aria-labelledby="member-heading">
    <header class="cqm-section-heading">
      <h2 id="member-heading">各成员周额度消耗监控（25% 警告红线）</h2>
      <div class="cqm-member-controls">
        <label class="cqm-limit-control" for="member-limit">成员红线 (%) <input id="member-limit" type="number" inputmode="decimal" min="5" max="100" step="any" value="25"></label>
        <button type="button" id="copy-broadcast">复制群播报</button>
      </div>
    </header>
    <p class="cqm-muted" id="member-limit-note" hidden>正在试算本页红线。</p>
    <div id="member-rows" class="cqm-member-rows"></div>
    <p id="no-devices" class="cqm-empty" hidden>尚无成员用量。可导入 summary.json 查看。</p>
    <p id="broadcast-status" class="cqm-copy-status" role="status"></p>
    <textarea id="broadcast-fallback" class="cqm-copy-fallback" aria-label="可手动复制的群播报" readonly hidden></textarea>
  </section>
  <div class="cqm-sections">
    <div class="cqm-panel cqm-overview">
      <section>
        <header class="cqm-section-heading"><h2>已用周额度归因</h2></header>
        <div class="cqm-donut-layout"><div id="donut"></div><div id="device-legend" class="cqm-legend"></div></div>
        <p id="donut-note" class="cqm-chart-note"></p>
      </section>
      <section>
        <header class="cqm-section-heading"><h2>关键告警</h2></header>
        <div id="alerts" class="cqm-alerts" aria-label="额度预警"></div>
        <p id="no-alerts" class="cqm-muted" hidden>当前没有额度预警。</p>
      </section>
    </div>
    <details id="model-details" class="cqm-panel cqm-details">
      <summary>展开查看：按模型消耗拆分与 Token / 缓存明细</summary>
      <p class="cqm-muted cqm-inline-metrics"><span id="cost"></span><span id="traffic"></span><span id="cache"></span></p>
      <header class="cqm-section-heading"><h2>模型分布</h2><p class="cqm-muted">按监控设备的等价加权成本</p></header>
      <p id="no-models" class="cqm-empty" hidden>当前没有模型用量记录。</p>
      <div id="model-layout" class="cqm-model-layout">
        <div id="model-bars" class="cqm-model-bars"></div>
        <div class="cqm-scroll">
          <table class="cqm-table cqm-model-table">
            <thead><tr><th scope="col">模型</th><th scope="col">加权成本</th><th scope="col">成本占比</th><th scope="col">账号百分点</th><th scope="col">Token</th><th scope="col">轮次</th></tr></thead>
            <tbody id="model-rows"></tbody>
          </table>
        </div>
      </div>
      <h3>成员 Token 明细</h3>
      <div id="device-table" class="cqm-scroll">
        <table class="cqm-table cqm-device-table">
          <thead><tr><th scope="col">成员 / 平台</th><th scope="col">状态</th><th scope="col">占已用</th><th scope="col">账号百分点</th><th scope="col">加权成本</th><th scope="col">Token 分布</th><th scope="col">会话 / 轮次</th></tr></thead>
          <tbody id="device-rows"></tbody>
        </table>
      </div>
      <p id="no-token-details" class="cqm-empty" hidden>尚无成员 Token 记录。</p>
    </details>
    <details id="timeline-details" class="cqm-panel cqm-details">
      <summary>展开查看：7 天分时并发趋势与校准诊断</summary>
      <header class="cqm-section-heading"><h2>成员并发时间线</h2><p class="cqm-muted">堆叠柱为成员等价加权成本，折线为官方周额度</p></header>
      <div id="timeline" class="cqm-scroll"></div>
      <div id="timeline-legend" class="cqm-timeline-legend"></div>
      <p id="timeline-detail" class="cqm-footnote"></p>
      <h3>校准诊断</h3>
      <p id="calibration-note" class="cqm-muted cqm-kpi-note"></p>
      <p id="primary" class="cqm-muted"></p>
    </details>
  </div>
</main>
"""

_DASHBOARD_JS = """
const svgNS = "http://www.w3.org/2000/svg";
const svg = (tag, attributes = {}, value = null) => {
  const node = document.createElementNS(svgNS, tag);
  for (const [name, content] of Object.entries(attributes)) node.setAttribute(name, content);
  if (value !== null) node.textContent = value;
  return node;
};
const money = (value, digits = 2) => number(value) === null ? "—" : "$" + value.toLocaleString(
  "en-US", {minimumFractionDigits: 2, maximumFractionDigits: digits});
const int = (value) => number(value) === null ? "—" : value.toLocaleString("zh-CN");
const compact = (value) => {
  if (number(value) === null) return "—";
  for (const [unit, size] of [["B", 1e9], ["M", 1e6], ["K", 1e3]]) {
    if (Math.abs(value) >= size) return (value / size).toFixed(2).replace(/\\.?0+$/, "") + unit;
  }
  return int(value);
};
const stamp = (epoch, iso) => number(epoch) === null
  ? (typeof iso === "string" && iso ? new Date(iso) : null) : new Date(epoch * 1000);
const dateFormat = new Intl.DateTimeFormat("zh-CN", {
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23"
});
const dateText = (date) => date && Number.isFinite(date.valueOf()) ? dateFormat.format(date) : "—";

function cacheRate(counts) {
  const cached = number(counts.cached_input_tokens);
  const uncached = number(counts.uncached_input_tokens);
  return cached !== null && uncached !== null && cached + uncached > 0
    ? cached / (cached + uncached) * 100 : null;
}

function appendCell(row, value, className) {
  const cell = element("td", null, className);
  if (value instanceof Element) cell.append(value);
  else if (value != null) cell.textContent = value;
  row.append(cell);
  return cell;
}

function renderAlerts(items) {
  const labels = {critical: "严重", warning: "预警", info: "提示"};
  const alerts = records(items).map((alert) => {
    const level = Object.prototype.hasOwnProperty.call(labels, alert.level) ? alert.level : "info";
    const node = element("div", null, "cqm-alert " + level);
    node.append(element("strong", labels[level]), element("span", alert.message || alert.code || "额度提醒"));
    if (alert.code) node.title = alert.code;
    return node;
  });
  get("alerts").replaceChildren(...alerts);
  get("no-alerts").hidden = alerts.length > 0;
}

function renderKpis(summary, attribution, devices) {
  const account = summary.account || {};
  const calibration = summary.calibration || {};
  const primary = number(account.primary_used_percent);
  const primaryReset = stamp(account.primary_resets_at, account.primary_resets_at_iso);
  get("weekly-used").textContent = percent(attribution.used);
  weeklyBar(get("weekly-bar"), attribution);
  get("primary").textContent = "5 小时短期窗口已用 " + percent(primary) + " · 重置时间 " + dateText(primaryReset);
  get("cost").textContent = "等价加权成本 " + money(account.total_monitored_cost_usd);
  get("traffic").textContent = "Token " + compact(account.total_monitored_tokens)
    + " · " + int(account.total_monitored_events) + " 轮";
  const accountRate = cacheRate(account);
  const inputRecords = devices.length && devices.every((device) =>
    number(device.cached_input_tokens) !== null && number(device.uncached_input_tokens) !== null);
  const summed = inputRecords ? devices.reduce((totals, device) => ({
    cached_input_tokens: totals.cached_input_tokens + device.cached_input_tokens,
    uncached_input_tokens: totals.uncached_input_tokens + device.uncached_input_tokens
  }), {cached_input_tokens: 0, uncached_input_tokens: 0}) : {};
  get("cache").textContent = "输入缓存命中率 " + percent(accountRate ?? cacheRate(summed));

  get("residual").textContent = percent(attribution.residual);
  const residualPart = attribution.parts.find((part) => part.name === residualName);
  get("residual-share").textContent = "占已用 " + percent(residualPart?.share);
  const coefficient = number(calibration.usd_per_percent);
  const confidence = {high: "高置信度", medium: "中置信度", low: "低置信度"};
  const calibrated = coefficient > 0 && (calibration.status === "calibrated" || calibration.manual_override);
  const pill = get("calibration");
  const detail = get("calibration-note");
  if (calibrated) {
    const qualifiers = [calibration.manual_override ? "手动校准" : "已校准"];
    if (Object.prototype.hasOwnProperty.call(confidence, calibration.confidence)) {
      qualifiers.push(confidence[calibration.confidence]);
    }
    qualifiers.push(money(coefficient, 4) + " / 1%");
    pill.textContent = qualifiers.join(" · ");
    detail.textContent = calibration.note || "残差为估算，可能包含其他未纳入监控的用量。";
  } else {
    pill.textContent = "待单机独跑校准";
    detail.textContent = calibration.note || "积累单机独跑区间后可估算未监控用量。";
  }
  pill.title = detail.textContent;
}

function renderDeviceTable(devices) {
  get("no-token-details").hidden = devices.length > 0;
  get("device-table").hidden = devices.length === 0;
  get("device-rows").replaceChildren(...devices.map((device, index) => {
    const row = element("tr");
    const name = appendCell(row, label(memberName(device), deviceColor(index)), "cqm-name");
    const platform = [device.os, device.arch].filter(Boolean).join(" / ");
    if (platform) name.append(element("span", platform, "cqm-badge"));
    const [status, color] = device.window_aligned === false ? ["跨周", "var(--cqm-residual)"]
      : (device.is_stale ?? device.stale) ? ["陈旧", "var(--cqm-unknown)"] : ["在线", "var(--cqm-series-a)"];
    const statusNode = element("span", null, "cqm-status");
    statusNode.append(key(color), element("span", status));
    const seen = dateText(stamp(device.last_seen_epoch, device.last_seen_iso));
    if (seen !== "—") statusNode.title = "最近采集 " + seen;
    appendCell(row, statusNode);
    const share = appendCell(row, percent(number(device.share_of_used_percent)), "cqm-nowrap");
    if (number(device.share_of_monitored_percent) !== null) {
      share.title = "占已监控成本 " + percent(device.share_of_monitored_percent);
    }
    appendCell(row, points(number(device.quota_points_used)), "cqm-nowrap");
    appendCell(row, money(device.weighted_cost_usd, 4), "cqm-nowrap");
    const tokens = appendCell(row, compact(device.total_tokens) + " Token", "cqm-nowrap");
    tokens.append(element("span", "未命中 " + compact(device.uncached_input_tokens)
      + " / 缓存 " + compact(device.cached_input_tokens) + " / 输出 " + compact(device.output_tokens), "cqm-subrow"));
    tokens.append(element("span", "输入缓存命中率 " + percent(cacheRate(device)), "cqm-subrow"));
    appendCell(row, int(device.sessions_counted) + " / " + int(device.events_counted), "cqm-nowrap");
    return row;
  }));
}

function renderDonut(attribution) {
  const {used, parts, total} = attribution;
  const chart = svg("svg", {
    viewBox: "0 0 100 100", class: "cqm-donut", role: "group", "aria-label": "已用周额度归因圆环图"
  });
  chart.append(svg("circle", {cx: 50, cy: 50, r: 38, fill: "none", stroke: "var(--cqm-remaining)", "stroke-width": 4}));
  const note = get("donut-note");
  const baseNote = used === null ? "缺少官方周额度数据"
    : used === 0 ? "当前窗口没有已用额度"
    : total - bounded(used) > 0.05 ? "估算合计高于官方用量，图形按估算占比显示"
    : "圆环表示已用额度内的分布";
  note.textContent = baseNote;
  const showSlice = (part) => {
    note.textContent = part.name + " · " + points(part.points) + " 账号百分点 · 占已用 " + percent(part.share);
  };
  const clearSlice = () => { note.textContent = baseNote; };
  let offset = 0;
  for (const part of parts) {
    if (part.width <= 0) continue;
    const span = part.width / bounded(used) * 100;
    const gap = span < 1.5 || span >= 99.9 ? 0 : 0.9;
    const ring = svg("circle", {
      cx: 50, cy: 50, r: 38, fill: "none", stroke: part.color, "stroke-width": 4,
      pathLength: 100, transform: "rotate(-90 50 50)",
      "stroke-dasharray": (span - gap) + " " + (100 - span + gap), "stroke-dashoffset": -offset,
      "data-slice": "", "aria-label": part.name + "，占已用 " + percent(part.share), tabindex: 0
    });
    ring.addEventListener("pointerenter", () => showSlice(part));
    ring.addEventListener("pointerleave", clearSlice);
    ring.addEventListener("focus", () => showSlice(part));
    ring.addEventListener("blur", clearSlice);
    chart.append(ring);
    offset += span;
  }
  chart.append(
    svg("text", {x: 50, y: 50, "text-anchor": "middle", class: "cqm-donut-main"}, percent(used)),
    svg("text", {x: 50, y: 59, "text-anchor": "middle", class: "cqm-donut-sub"}, "账号周额度已用")
  );
  get("donut").replaceChildren(chart);
  get("device-legend").replaceChildren(...parts.map((part) => {
    const entry = element("div", null, "cqm-legend-row");
    entry.append(label(part.name, part.color), element("strong", percent(part.share), "cqm-number"));
    return entry;
  }));
}

function renderModels(models) {
  get("no-models").hidden = models.length > 0;
  get("model-layout").hidden = models.length === 0;
  const bars = [];
  const rows = [];
  for (const model of models) {
    const name = String(model.model || "未知模型");
    const share = number(model.share_of_cost_percent);
    const entry = element("div");
    const legend = element("div", null, "cqm-legend-row");
    legend.append(element("span", name, "cqm-labeled-key"), element("strong", percent(share), "cqm-number"));
    const bar = element("div", null, "cqm-bar");
    drawBar(bar, [{name, width: share || 0, points: share, color: "var(--cqm-series-a)"}],
      name + "成本占比 " + percent(share));
    entry.append(legend, bar);
    bars.push(entry);

    const row = element("tr");
    const nameCell = appendCell(row, element("span", name, "cqm-name"));
    if (model.is_fallback) {
      const fallback = element("div");
      fallback.append(element("span", "回退价格", "cqm-badge"));
      nameCell.append(fallback);
    }
    appendCell(row, money(model.weighted_cost_usd, 4), "cqm-nowrap");
    appendCell(row, percent(share), "cqm-nowrap");
    appendCell(row, points(number(model.quota_points_used)), "cqm-nowrap");
    const tokenCell = appendCell(row, compact(model.total_tokens), "cqm-nowrap");
    tokenCell.title = "未命中 " + int(model.uncached_input_tokens) + " / 缓存 "
      + int(model.cached_input_tokens) + " / 输出 " + int(model.output_tokens);
    appendCell(row, int(model.events_counted), "cqm-nowrap");
    rows.push(row);
  }
  get("model-bars").replaceChildren(...bars);
  get("model-rows").replaceChildren(...rows);
}

function renderTimeline(buckets, devices) {
  const host = get("timeline");
  const detail = get("timeline-detail");
  const legend = get("timeline-legend");
  legend.replaceChildren();
  detail.textContent = "";
  if (!buckets.length) {
    host.replaceChildren(element("p", "当前没有小时用量记录。", "cqm-empty"));
    return;
  }

  const series = new Map(devices.map((device, index) =>
    [device.id, {name: memberName(device), color: deviceColor(index)}])
    .filter(([id]) => id != null).map(([id, style]) => [String(id), style]));
  const data = buckets.slice().sort((a, b) => (number(a.bucket_epoch) || 0) - (number(b.bucket_epoch) || 0))
    .map((bucket) => {
      const entries = Object.entries(bucket.by_device || {}).filter(([, value]) => number(value) > 0);
      for (const [id] of entries) {
        if (!series.has(id)) series.set(id, {name: id, color: deviceColor(series.size)});
      }
      const stack = entries.reduce((total, [, value]) => total + value, 0);
      const total = Math.max(stack, number(bucket.total_cost_usd) || 0);
      return {bucket, entries, total, other: total - stack};
    });
  const highest = data.reduce((value, row) => Math.max(value, row.total), 0);
  const base = Math.pow(10, Math.floor(Math.log10(highest || 1)));
  const scale = Math.ceil(highest / base * 2) / 2 * base || 1;
  const width = 900, height = 236, left = 56, right = 844, top = 25, bottom = 201;
  const first = number(data[0].bucket.bucket_epoch);
  const last = number(data[data.length - 1].bucket.bucket_epoch);
  const hasHourlyScale = first !== null && last !== null && last > first
    && data.every(({bucket}) => number(bucket.bucket_epoch) !== null);
  const hours = hasHourlyScale ? (last - first) / 3600 + 1 : data.length;
  const step = (right - left) / hours;
  const barWidth = Math.min(38, step * 0.77);
  const costY = (value) => bottom - value / scale * (bottom - top);
  const officialY = (value) => bottom - bounded(value) / 100 * (bottom - top);
  const chart = svg("svg", {viewBox: "0 0 " + width + " " + height, class: "cqm-chart",
    role: "group", "aria-label": "逐小时加权成本堆叠柱和官方周额度折线"});
  chart.append(
    svg("text", {x: left, y: 13}, "成本 ($)"),
    svg("text", {x: right, y: 13, "text-anchor": "end"}, "周额度 (%)")
  );
  for (let index = 0; index <= 4; index++) {
    const fraction = index / 4;
    const y = costY(scale * fraction);
    chart.append(
      svg("line", {x1: left, x2: right, y1: y, y2: y, stroke: "var(--cqm-line)"}),
      svg("text", {x: left - 8, y: y + 4, "text-anchor": "end"},
        (scale * fraction).toLocaleString("en-US", {maximumSignificantDigits: 3})),
      svg("text", {x: right + 8, y: y + 4}, String(fraction * 100))
    );
  }

  const hits = [];
  let line = "";
  let drawing = false;
  let hasOtherCost = false;
  const officialDots = [];
  const labelStep = Math.max(1, Math.ceil(data.length / 6));
  const idleDetail = "圆点标记有成本且仅有一名成员活跃的小时。悬停柱或按 Tab 可查看分桶明细。";
  detail.textContent = idleDetail;
  data.forEach(({bucket, entries, total, other}, index) => {
    const slot = hasHourlyScale ? (bucket.bucket_epoch - first) / 3600 : index;
    const center = left + step * (slot + 0.5);
    const hour = dateText(stamp(bucket.bucket_epoch, bucket.bucket_iso));
    const official = number(bucket.secondary_used_percent);
    const parts = [];
    let accumulated = 0;
    const appendBar = (value, color, name) => {
      const y = costY(accumulated + value);
      chart.append(svg("rect", {
        x: center - barWidth / 2, y, width: barWidth, height: costY(accumulated) - y, fill: color
      }));
      accumulated += value;
      parts.push(name + " " + money(value, 4));
    };
    for (const [id, value] of entries) {
      const seriesEntry = series.get(id);
      appendBar(value, seriesEntry.color, seriesEntry.name);
    }
    if (other > 1e-6) {
      hasOtherCost = true;
      appendBar(other, "var(--cqm-unknown)", "未列设备成本");
    }
    if (entries.length === 1 && other <= 1e-6) {
      chart.append(svg("circle", {cx: center, cy: 210, r: 2.4, fill: "var(--cqm-solo)"}));
    }
    if (official === null) {
      drawing = false;
    } else {
      const y = officialY(official);
      line += (drawing ? " L " : " M ") + center + " " + y;
      if (data.length <= 30) officialDots.push(svg("circle", {cx: center, cy: y, r: 2.5, fill: "var(--cqm-ink)"}));
      drawing = true;
    }
    if (index % labelStep === 0) {
      chart.append(svg("text", {x: center, y: 229, "text-anchor": "middle"}, hour));
    }
    const summary = [hour, "合计 " + money(total, 4), "官方周额度 " + percent(official), ...parts].join(" · ");
    const hit = svg("rect", {
      x: left + step * slot, y: top, width: step, height: bottom - top, fill: "transparent",
      tabindex: 0, "data-bucket": "", "aria-label": summary
    });
    hit.append(svg("title", {}, summary));
    hit.addEventListener("pointerenter", () => { detail.textContent = summary; });
    hit.addEventListener("pointerleave", () => { detail.textContent = idleDetail; });
    hit.addEventListener("focus", () => { detail.textContent = summary; });
    hit.addEventListener("blur", () => { detail.textContent = idleDetail; });
    hits.push(hit);
  });
  if (line) {
    chart.append(svg("path", {d: line, fill: "none", stroke: "var(--cqm-ink)", "stroke-width": 2,
      "stroke-linejoin": "round", "stroke-linecap": "round"}), ...officialDots);
  }
  chart.append(...hits);
  host.replaceChildren(chart);
  for (const {name, color} of series.values()) legend.append(label(name, color));
  if (hasOtherCost) legend.append(label("未列设备成本", "var(--cqm-unknown)"));
  if (line) legend.append(label("官方周额度", "var(--cqm-ink)"));
  legend.append(label("单成员活跃", "var(--cqm-solo)"));
}

const payload = JSON.parse(get("cqm-data").textContent);
let current = payload.summary;
let requestId = 0;
let limitOverride = null;
let currentMemberPlans = [];

function updateCountdown() {
  if (!current) return;
  const window = current.window || {};
  const generated = stamp(current.generated_at_epoch, current.generated_at);
  const reset = stamp(window.resets_at, window.resets_at_iso);
  const reference = current.is_demo && generated ? generated.valueOf() : Date.now();
  let remaining = reset ? Math.ceil((reset.valueOf() - reference) / 1000) : null;
  if (!Number.isFinite(remaining)) {
    remaining = null;
    const initial = number(window.seconds_remaining);
    if (initial > 0) {
      const age = generated && Number.isFinite(generated.valueOf())
        ? Math.max(0, (reference - generated.valueOf()) / 1000) : 0;
      remaining = initial - age;
    }
  }
  let value = "—";
  if (remaining !== null) {
    if (remaining <= 0) value = "已到重置时间";
    else {
      const minutes = Math.ceil(remaining / 60);
      value = Math.floor(minutes / 1440) + " 天 " + Math.floor(minutes % 1440 / 60)
        + " 小时 " + minutes % 60 + " 分";
    }
  }
  get("weekly-reset").textContent = "重置倒计时 " + value;
}


function readWeek(summary) {
  const window = summary.window || {};
  const generated = number(summary.generated_at_epoch) ?? ((stamp(null, summary.generated_at)?.valueOf() ?? NaN) / 1000);
  const start = number(window.start_epoch);
  const reset = number(window.resets_at) ?? ((stamp(null, window.resets_at_iso)?.valueOf() ?? NaN) / 1000);
  const duration = (number(window.window_minutes) ?? 10080) / 1440;
  const inferredElapsed = Number.isFinite(generated) && start !== null ? Math.max(0, (generated - start) / 86400) : null;
  const inferredRemaining = Number.isFinite(generated) && Number.isFinite(reset) ? Math.max(0, (reset - generated) / 86400) : null;
  const elapsed = number(window.elapsed_days) ?? inferredElapsed;
  const remaining = number(window.remaining_days) ?? inferredRemaining
    ?? (number(window.seconds_remaining) > 0 ? window.seconds_remaining / 86400 : null);
  const progress = number(window.progress_percent) ?? (elapsed === null || duration <= 0 ? null : bounded(elapsed / duration * 100));
  return {elapsed, remaining, progress};
}

function memberHeartbeat(member, summary) {
  const heartbeat = element("span", null, "cqm-heartbeat");
  const sampled = number(summary.generated_at_epoch);
  const seen = number(member.last_seen_epoch);
  const age = number(member.stale_hours_ago) ?? (sampled !== null && seen !== null ? Math.max(0, sampled - seen) / 3600 : null);
  const stale = member.is_stale ?? member.stale ?? (age > 24);
  const name = stale ? (age === null ? "未同步" : "未同步 " + age.toFixed(1) + "h")
    : member.window_aligned === false ? "跨周" : "在线";
  heartbeat.append(key(stale || member.window_aligned === false ? "var(--cqm-unknown)" : "var(--cqm-series-a)"), element("span", name));
  const lastSeen = dateText(stamp(member.last_seen_epoch, member.last_seen_iso));
  if (lastSeen !== "—") heartbeat.title = "最近采集 " + lastSeen;
  return heartbeat;
}

function dashboardMemberRow(plan, maxUsed, summary) {
  const {member, used, limit, remaining, daily, projected, state, pace, share} = plan;
  const row = element("article", null, "cqm-member cqm-number");
  row.dataset.memberStatus = state;
  row.style.setProperty("--cqm-row-hue", used === null ? "var(--cqm-line)" : getMemberHeat(used, limit).hue);
  const identity = element("div");
  const head = element("header", null, "cqm-member-head");
  head.append(element("h3", memberName(member)));
  if (member.os) {
    const platform = element("span", member.os === "Darwin" ? "macOS" : member.os, "cqm-badge cqm-muted");
    if (member.arch) platform.title = member.arch;
    head.append(platform);
  }
  head.append(memberHeartbeat(member, summary), memberBadge(plan));
  const metric = element("div", null, "cqm-member-metric");
  metric.append(element("strong", percent(used), "cqm-member-number"),
    element("span", "占总周额度 · 红线 " + limitText(limit), "cqm-member-context"));
  identity.append(head, metric);

  const visuals = element("div");
  const context = [];
  if (used !== null) {
    context.push(state === "exceeded" ? "超过红线 " + percent(Math.max(0, used - limit))
      : "距离红线剩 " + percent(remaining));
    if (pace && projected !== null && state !== "approaching") context.push("按当前节奏预计达 " + percent(projected));
    if (daily !== null && state !== "exceeded") context.push("日均可用 " + percent(daily) + "/天");
  } else {
    context.push("等待当前周窗口的成员用量");
  }
  visuals.append(memberTrack(plan, maxUsed), element("p", context.join(" · "), "cqm-member-pace"));

  const footer = "等价成本 " + money(member.weighted_cost_usd) + " · 占已用池 " + percent(share)
    + " · " + int(member.sessions_counted) + " 个会话";
  row.append(identity, visuals, element("p", footer, "cqm-member-footer"));
  return row;
}

const memberAlertCodes = {
  exceeded: "MEMBER_QUOTA_EXCEEDED", approaching: "MEMBER_QUOTA_NEAR_LIMIT", pace: "MEMBER_PACE_WARNING"
};

function adjustedAlerts(summary, plans) {
  const original = records(summary.alerts);
  const codes = Object.values(memberAlertCodes);
  const existing = new Set(original.map((alert) => alert.code));
  const retained = limitOverride === null ? original : original.filter((alert) => !codes.includes(alert.code));
  const adjusted = plans.filter((plan) => codes.includes(memberAlertCodes[plan.state])).map((plan) => {
    const detail = plan.state === "pace" && plan.projected !== null ? "，预计达 " + percent(plan.projected) : "";
    return {
      level: plan.state === "exceeded" ? "critical" : "warning",
      code: memberAlertCodes[plan.state],
      message: memberName(plan.member) + " · " + plan.badge + " · 已用 " + percent(plan.used) + detail
    };
  });
  return adjusted.filter((alert) => limitOverride !== null || !existing.has(alert.code)).concat(retained);
}

function renderMembers(summary) {
  const account = summary.account || {};
  const {elapsed, remaining, progress} = readWeek(summary);
  const accountLimit = defaultMemberLimit(account);
  const shownLimit = limitOverride ?? accountLimit;
  const plans = records(summary.devices).map((member) =>
    memberPlan(member, accountLimit, limitOverride, elapsed, remaining, number(account.secondary_used_percent)));
  currentMemberPlans = plans;
  const maxUsed = plans.reduce((max, plan) => Math.max(max, plan.used ?? 0), 0);
  get("member-rows").replaceChildren(...plans.map((plan) => dashboardMemberRow(plan, maxUsed, summary)));
  get("no-devices").hidden = plans.length > 0;

  const counts = {exceeded: 0, approaching: 0, pace: 0, ok: 0, unknown: 0};
  for (const plan of plans) counts[plan.state]++;
  const health = get("member-health");
  health.dataset.memberStatus = ["exceeded", "approaching", "pace", "ok"].find((state) => counts[state] > 0) || "unknown";
  health.textContent = counts.exceeded + " 超限 · " + counts.approaching + " 逼近";
  get("member-health-note").textContent = "共 " + plans.length + " 成员" + (counts.pace ? " · " + counts.pace + " 节奏预警" : "");
  get("member-limit-kpi").textContent = limitText(shownLimit);
  get("member-heading").textContent = "各成员周额度消耗监控（" + limitText(shownLimit) + " 警告红线）";
  get("member-limit-note").hidden = limitOverride === null;
  get("week-progress").textContent = "本周进度 " + percent(progress);
  renderAlerts(adjustedAlerts(summary, plans));
}

function groupBroadcast() {
  const account = current.account || {};
  const limit = limitOverride ?? defaultMemberLimit(account);
  const residual = number(account.residual_quota_points);
  const lines = [
    "Codex 账号周额度播报",
    "总消耗 " + percent(number(account.secondary_used_percent)) + " · " + get("weekly-reset").textContent,
    "成员警告红线 " + limitText(limit)
  ];
  for (const plan of currentMemberPlans) {
    const details = plan.state === "pace" && plan.projected !== null ? "（预计 " + percent(plan.projected) + "）" : "";
    const name = memberName(plan.member).replace(/[\\r\\n]+/g, " ");
    const ownLimit = plan.limit === limit ? "" : " · 红线 " + limitText(plan.limit);
    lines.push(memberStates[plan.state].icon + " " + name + " " + percent(plan.used)
      + " · " + plan.badge + details + ownLimit);
  }
  if (!currentMemberPlans.length) lines.push("⚪ 暂无成员数据");
  lines.push("⚪ 未统计端残差（Web / App）" + (residual === null ? "待校准" : percent(residual)));
  return lines.join("\\n");
}

async function copyBroadcast() {
  updateCountdown();
  const text = groupBroadcast();
  const status = get("broadcast-status");
  const fallback = get("broadcast-fallback");
  try {
    await navigator.clipboard.writeText(text);
    status.textContent = "已复制群播报";
    fallback.hidden = true;
  } catch {
    fallback.value = text;
    fallback.hidden = false;
    fallback.focus();
    fallback.select();
    status.textContent = "已选中群播报，可使用系统复制快捷键";
  }
}

const limitInput = get("member-limit");
limitInput.addEventListener("input", () => {
  if (limitInput.value === "" || !limitInput.validity.valid) return;
  limitOverride = limitInput.valueAsNumber;
  get("broadcast-status").textContent = "";
  get("broadcast-fallback").hidden = true;
  renderMembers(current);
});
limitInput.addEventListener("change", () => {
  if (limitInput.value === "" || !limitInput.validity.valid) {
    limitInput.value = String(limitOverride ?? defaultMemberLimit(current.account));
  }
});
get("copy-broadcast").addEventListener("click", copyBroadcast);
function render(summary, source) {
  current = summary;
  const account = summary.account || {};
  const plan = get("plan");
  plan.textContent = account.plan_type ? String(account.plan_type).toUpperCase() : "";
  plan.hidden = !plan.textContent;
  get("source").hidden = false;
  get("source").textContent = source;
  const generated = dateText(stamp(summary.generated_at_epoch, summary.generated_at));
  get("timestamp").textContent = generated === "—" ? "采集时间未知" : "数据更新 " + generated;
  const devices = records(summary.devices);
  const attribution = quotaParts(summary);
  limitInput.value = String(limitOverride ?? defaultMemberLimit(account));
  get("broadcast-status").textContent = "";
  get("broadcast-fallback").hidden = true;
  renderMembers(summary);
  renderKpis(summary, attribution, devices);
  renderDeviceTable(devices);
  renderDonut(attribution);
  renderModels(records(summary.models));
  renderTimeline(records(summary.timeline), devices);
  updateCountdown();
}

function setMessage(message) { get("message").textContent = message; }

function validated(summary) {
  if (!summary || typeof summary !== "object" || Array.isArray(summary)
      || !summary.account || typeof summary.account !== "object" || Array.isArray(summary.account)
      || !Array.isArray(summary.devices)) {
    throw new Error("应包含 account 对象和 devices 列表");
  }
  return summary;
}

async function refresh() {
  const id = ++requestId;
  get("refresh").disabled = true;
  setMessage("正在刷新 API 数据…");
  try {
    const response = await fetch(payload.api_url, {cache: "no-store"});
    if (!response.ok) throw new Error("HTTP " + response.status);
    const summary = validated(await response.json());
    if (id !== requestId) return;
    render(summary, "API 实时数据");
    setMessage("API 数据已刷新");
  } catch (error) {
    if (id === requestId) setMessage("刷新失败 · " + error.message);
  } finally {
    get("refresh").disabled = false;
  }
}

get("pick").addEventListener("click", () => get("file").click());
get("file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  const id = ++requestId;
  try {
    const summary = validated(JSON.parse((await file.text()).replace(/^\\uFEFF/, "")));
    if (id !== requestId) return;
    render(summary, summary.is_demo ? "示例数据" : "本地文件");
    setMessage("已打开 " + file.name);
  } catch (error) {
    if (id === requestId) setMessage("无法读取 summary.json · " + error.message);
  }
});

render(current, current.is_demo ? "示例数据" : "汇总快照");
if (payload.api_url) {
  get("refresh").hidden = false;
  get("refresh").addEventListener("click", refresh);
  if (payload.auto_refresh) refresh();
}
setInterval(updateCountdown, 1000 * 10);
"""


def _html_document(title: str, body: str, styles: str, data: dict, script: str) -> str:
    safe_title = escape(title)
    # Escape HTML-significant characters inside the script raw-text element.
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    encoded = encoded.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{safe_title}</title>\n<style>{_BASE_CSS}{styles}</style>\n</head>\n<body>\n"
        f'{body}\n<script type="application/json" id="cqm-data">{encoded}</script>\n'
        f"<script>\n(() => {{\n'use strict';\n{_SHARED_JS}{script}\n}})();\n</script>\n</body>\n</html>\n"
    )


def render_dashboard_html(
    summary: dict | None = None,
    api_url: str | None = None,
    title: str = _DEFAULT_TITLE,
) -> str:
    """Render an offline dashboard, with optional live API refresh."""
    auto_refresh = summary is None and bool(api_url)
    if summary is None:
        summary = {"account": {}, "devices": []} if auto_refresh else build_demo_summary()
    data = {"summary": summary, "api_url": api_url, "auto_refresh": auto_refresh}
    return _html_document(
        title, _DASHBOARD_BODY.replace("__TITLE__", escape(title)), _DASHBOARD_CSS, data, _DASHBOARD_JS
    )


def _write_html(output_path: str | Path, document: str) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(document.encode("utf-8"))
    return path


def write_dashboard_html(
    output_path: str | Path,
    summary: dict | None = None,
    api_url: str | None = None,
    title: str = _DEFAULT_TITLE,
) -> Path:
    """Write a UTF-8 dashboard to the given path and return it."""
    return _write_html(output_path, render_dashboard_html(summary, api_url, title))
