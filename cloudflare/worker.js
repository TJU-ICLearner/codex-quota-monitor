// Standalone Cloudflare Worker. Refresh the dashboard with python3 cloudflare/build_worker.py.

const WINDOW_TOLERANCE = 600;
const ACTIVITY_PADDING = 300;
const DAY_SECONDS = 24 * 3600;
const WEEK_MINUTES = 7 * 24 * 60;
const MAX_BODY_BYTES = 2 * 1024 * 1024;
const MAX_CONFIG_BYTES = 256 * 1024;
const HISTORY_TTL = 90 * DAY_SECONDS;
const COOKIE_NAME = "cqm_token";
const ENCODER = new TextEncoder();
const DECODER = new TextDecoder("utf-8", { fatal: true });
const DATA_ROUTE_METHODS = new Map([
  ["/api/summary", ["GET"]], ["/api/devices", ["GET"]], ["/api/history", ["GET"]],
  ["/api/snapshot", ["POST"]], ["/api/members-config", ["GET", "PUT", "POST"]], ["/api/devices/delete", ["POST"]],
]);
const DEVICE_ROUTE = "/api/devices/";
const DEVICE_ID = /^[a-z0-9][a-z0-9_-]{0,127}$/;
const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
  "Access-Control-Allow-Headers": "Authorization, Content-Type",
};
const USAGE_FIELDS = [
  "events_counted", "input_tokens", "uncached_input_tokens", "cached_input_tokens",
  "cache_write_input_tokens", "output_tokens", "reasoning_output_tokens", "total_tokens",
];
const MEMBER_TOTAL_FIELDS = [
  "weighted_cost_usd", "quota_points_used", "share_of_used_percent", "share_of_monitored_percent",
  "events_deduped", "sessions_counted", ...USAGE_FIELDS,
];

// BEGIN GENERATED DASHBOARD
const DASHBOARD_HTML = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Codex 成员周额度监控</title>
<style>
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


/* Dashboard palette is scoped so the product introduction and Orca can keep their own themes. */
.cqm-page {
  color-scheme: light;
  --cqm-canvas: light-dark(#f8fafc, #090d16);
  --cqm-aura: light-dark(rgba(59, 130, 246, .09), rgba(99, 102, 241, .14));
  --cqm-surface: light-dark(#fff, #111827);
  --cqm-line: light-dark(rgba(15, 23, 42, .08), rgba(255, 255, 255, .09));
  --cqm-ink: light-dark(#0f172a, #f1f5f9);
  --cqm-muted: light-dark(#64748b, #a4b2c4);
  --cqm-accent: #2563eb;
  --cqm-accent-ink: light-dark(#1d4ed8, #a5b4fc);
  --cqm-accent-bg: light-dark(#eef2ff, #21284c);
  --cqm-series-a: #3b82f6;
  --cqm-series-b: #8b5cf6;
  --cqm-series-c: #06b6d4;
  --cqm-series-d: #ec4899;
  --cqm-residual: #f59e0b;
  --cqm-unknown: light-dark(#7d8da3, #9aabc3);
  --cqm-remaining: light-dark(rgba(15, 23, 42, .07), rgba(255, 255, 255, .09));
  --cqm-solo: light-dark(#0f766e, #5eead4);
  --cqm-positive: light-dark(#087755, #6ee7b7);
  --cqm-neutral: light-dark(#f5f7fb, #182235);
  --cqm-elevation: 0 1px 2px light-dark(rgba(15, 23, 42, .04), rgba(0, 0, 0, .22));
  --cqm-depth: 0 10px 28px -16px light-dark(rgba(15, 23, 42, .08), rgba(0, 0, 0, .7));
  background: radial-gradient(ellipse 90% 340px at 50% -110px, var(--cqm-aura), transparent 72%), var(--cqm-canvas);
  color: var(--cqm-ink);
  padding: clamp(16px, 3.1vw, 48px) clamp(14px, 3vw, 44px) 22px;
}
@media (prefers-color-scheme: dark) {
  .cqm-page:not([data-cqm-theme]) { color-scheme: dark; }
}
.cqm-page[data-cqm-theme="dark"] { color-scheme: dark; }
.cqm-page[data-cqm-theme="light"] { color-scheme: light; }
.cqm-shell { max-width: 1120px; margin-inline: auto; }
.cqm-page .cqm-panel {
  background: var(--cqm-surface); border: 1px solid var(--cqm-line);
  border-radius: 16px; padding: 18px 20px; box-shadow: var(--cqm-elevation), var(--cqm-depth);
}
.cqm-header { display: flex; align-items: center; justify-content: space-between; gap: 13px 24px; flex-wrap: wrap; margin-bottom: 22px; }
.cqm-identity { display: flex; gap: 12px; align-items: center; min-width: 0; }
.cqm-identity > div { min-width: 0; }
.cqm-mark {
  display: grid; place-items: center; width: 40px; height: 40px; flex: 0 0 40px;
  border-radius: 13px; color: #fff; background: linear-gradient(145deg, #3b82f6, #4f46e5 85%);
  box-shadow: 0 4px 10px -3px rgba(79, 70, 229, .55), inset 0 1px 1px rgba(255, 255, 255, .28);
}
.cqm-mark svg { width: 22px; height: 22px; }
.cqm-header h1 { font-size: clamp(20px, 2.4vw, 26px); font-weight: 740; letter-spacing: -.025em; line-height: 1.18; overflow-wrap: anywhere; }
.cqm-actions, .cqm-meta { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.cqm-meta { margin-top: 4px; font-size: 11.5px; color: var(--cqm-muted); gap: 5px 7px; }
.cqm-meta > span:not(:first-child)::before { content: "·"; margin-inline-end: 7px; opacity: .72; }
.cqm-source { display: inline-flex; align-items: center; gap: 5px; }
.cqm-source::before {
  content: ""; width: 6px; height: 6px; border-radius: 50%;
  background: var(--cqm-unknown);
}
.cqm-source[data-live="true"]::before {
  background: #10b981; box-shadow: 0 0 0 3px rgba(16, 185, 129, .15); animation: cqm-live 2s ease-out 3;
}
@keyframes cqm-live { 70% { box-shadow: 0 0 0 6px rgba(16, 185, 129, 0); } }
.cqm-action, .cqm-stepper button {
  min-height: 36px; padding: 6px 11px; border-radius: 999px; font-size: 12px;
  transition: background .15s, box-shadow .15s, transform .15s, border-color .15s;
}
.cqm-action svg, .cqm-stepper svg { width: 15px; height: 15px; flex-shrink: 0; }
.cqm-action-primary {
  padding-inline: 13px; color: #fff; border-color: transparent;
  background: light-dark(#0f172a, #4446cf);
  box-shadow: 0 3px 8px -5px rgba(30, 41, 59, .8);
}
.cqm-action-primary:hover {
  transform: translateY(-1px); border-color: transparent; background: light-dark(#24334c, #5054dc);
  box-shadow: 0 6px 13px -6px rgba(37, 50, 112, .75);
}
.cqm-action-icon { width: 36px; padding: 0; }
.cqm-action [data-cqm-icon="moon"] { display: block; }
.cqm-action [data-cqm-icon="sun"] { display: none; }
.cqm-page[data-theme-current="dark"] [data-cqm-icon="moon"] { display: none; }
.cqm-page[data-theme-current="dark"] [data-cqm-icon="sun"] { display: block; }
.cqm-source-message, .cqm-copy-status { margin: -8px 0 12px; color: var(--cqm-muted); font-size: 12px; overflow-wrap: anywhere; }
.cqm-source-message:empty, .cqm-copy-status:empty { display: none; }
.cqm-copy-fallback {
  display: block; width: 100%; min-width: 0; min-height: 100px; margin-bottom: 12px; padding: 10px;
  color: inherit; background: var(--cqm-surface); border: 1px solid var(--cqm-line); border-radius: 8px;
}
.cqm-kpis { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: 12px; }
.cqm-kpi { display: grid; align-content: start; gap: 7px; }
.cqm-kpi h2 { color: var(--cqm-muted); font-size: 12px; font-weight: 700; letter-spacing: .035em; }
.cqm-kpi-value { font-size: clamp(30px, 3vw, 34px); font-weight: 740; line-height: 1.08; letter-spacing: -.055em; white-space: nowrap; }
.cqm-kpi p { font-size: 11.5px; }
.cqm-kpi .cqm-bar { height: 8px; border-radius: 999px; }
.cqm-support { display: flex; align-items: baseline; flex-wrap: wrap; gap: 3px 8px; }
.cqm-kpi-note { overflow-wrap: anywhere; }
.cqm-health { font-size: clamp(15px, 2vw, 18px); font-weight: 740; min-height: 29px; }
.cqm-page [data-member-status="exceeded"] { --cqm-status-color: light-dark(#b91c1c, #fca5a5); }
.cqm-page [data-member-status="approaching"] { --cqm-status-color: light-dark(#b34718, #fdba9b); }
.cqm-page [data-member-status="pace"] { --cqm-status-color: light-dark(#88560c, #fbd38d); }
.cqm-page [data-member-status="ok"] { --cqm-status-color: var(--cqm-positive); }
.cqm-health[data-member-status] { color: var(--cqm-status-color); }
.cqm-page .cqm-chip { color: var(--cqm-accent-ink); background: var(--cqm-accent-bg); border-color: transparent; }
.cqm-members { margin-top: 15px; }
.cqm-section-heading { display: flex; justify-content: space-between; align-items: baseline; gap: 7px 16px; flex-wrap: wrap; margin-bottom: 13px; }
.cqm-section-heading h2 { font-size: 17px; font-weight: 740; letter-spacing: -.02em; }
.cqm-section-heading p { font-size: 12px; }
.cqm-members > .cqm-section-heading { align-items: center; }
.cqm-member-controls, .cqm-limit-control, .cqm-stepper { display: flex; align-items: center; gap: 7px; }
.cqm-limit-control { color: var(--cqm-muted); font-size: 12px; font-weight: 650; }
.cqm-stepper { gap: 0; border: 1px solid var(--cqm-line); border-radius: 10px; background: var(--cqm-neutral); }
.cqm-stepper button { min-width: 29px; min-height: 30px; padding: 0; border: 0; border-radius: 8px; background: transparent; }
.cqm-stepper button:hover { background: var(--cqm-accent-bg); color: var(--cqm-accent-ink); }
.cqm-stepper input {
  width: 43px; min-height: 30px; text-align: center; border: 0; border-inline: 1px solid var(--cqm-line); border-radius: 0;
  padding: 0 2px; color: var(--cqm-ink); background: var(--cqm-surface); appearance: textfield; font-weight: 700;
}
.cqm-stepper input::-webkit-inner-spin-button, .cqm-stepper input::-webkit-outer-spin-button { appearance: none; margin: 0; }
.cqm-limit-note { margin: -2px 0 8px; font-size: 12px; }
.cqm-member-rows { display: grid; gap: 8px; }
.cqm-member {
  display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 6px 12px;
  padding: 16px 18px; border-radius: 14px; border: 1px solid var(--cqm-line);
  background: var(--cqm-surface); transition: transform .15s, box-shadow .15s, border-color .15s;
}
.cqm-member:hover {
  border-color: color-mix(in srgb, var(--cqm-status-color) 28%, var(--cqm-line));
  box-shadow: var(--cqm-depth);
}
.cqm-member[data-member-status="exceeded"] {
  border-color: transparent;
  background: linear-gradient(light-dark(#fff7f7, #211b27), light-dark(#fff7f7, #211b27)) padding-box,
    linear-gradient(105deg, rgba(239, 68, 68, .55), rgba(239, 68, 68, .10) 74%) border-box;
}
.cqm-member[data-member-status="approaching"] {
  border-color: color-mix(in srgb, #f97316 21%, var(--cqm-line));
  background: linear-gradient(105deg, color-mix(in srgb, #f97316 5%, var(--cqm-surface)), var(--cqm-surface) 80%);
}
.cqm-member-head, .cqm-member-meta, .cqm-inline-metrics { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 7px; min-width: 0; }
.cqm-member-head { flex-wrap: nowrap; gap: 9px; }
.cqm-avatar {
  flex: 0 0 36px; height: 36px; border-radius: 50%; display: grid; place-items: center;
  color: var(--cqm-status-color); background: color-mix(in srgb, var(--cqm-row-hue) 13%, var(--cqm-surface));
  border: 1px solid color-mix(in srgb, var(--cqm-row-hue) 16%, var(--cqm-line)); font-size: 16px; font-weight: 740;
}
.cqm-member-meta h3 { overflow-wrap: anywhere; font-size: 15.5px; font-weight: 740; letter-spacing: -.015em; }
.cqm-os { background: var(--cqm-neutral); padding: 1px 6px; }
.cqm-member-metric { display: grid; justify-items: end; gap: 2px; white-space: nowrap; }
.cqm-member-number { font-size: 24px; line-height: 1; letter-spacing: -.045em; }
.cqm-member[data-member-status] .cqm-member-number {
  color: color-mix(in srgb, var(--cqm-row-hue) 57%, var(--cqm-ink));
}
.cqm-member[data-member-status="exceeded"] .cqm-member-number { color: var(--cqm-status-color); }
.cqm-member-context, .cqm-member-footer, .cqm-member-remaining { font-size: 11.5px; color: var(--cqm-muted); }
.cqm-member-context { margin-inline-start: 5px; }
.cqm-member-remaining { font-weight: 650; }
.cqm-member[data-member-status="exceeded"] .cqm-member-remaining { color: var(--cqm-status-color); }
.cqm-member-footer { grid-column: 1 / -1; display: flex; flex-wrap: wrap; align-items: center; gap: 3px 7px; font-size: 12px; }
.cqm-member-footer > span + span::before { content: "·"; color: var(--cqm-muted); margin-inline-end: 6px; }
.cqm-member-footer [data-pace] { color: var(--cqm-status-color); }
.cqm-heartbeat { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
.cqm-heartbeat .cqm-key { width: 6px; height: 6px; flex-basis: 6px; border-radius: 50%; }
.cqm-heartbeat.is-stale { color: light-dark(#a34d16, #fdba9b); }
.cqm-member-track {
  grid-column: 1 / -1; padding-top: 18px; padding-bottom: 14px;
  --cqm-member-line: light-dark(#dc2626, #fb9191);
}
.cqm-member-rail { height: 14px; overflow: visible; border-radius: 999px; box-shadow: inset 0 1px 2px rgba(15, 23, 42, .08); }
.cqm-member-fill { border-radius: 999px; box-shadow: inset 0 1px 1px rgba(255, 255, 255, .33); }
.cqm-member:is([data-member-status="exceeded"], [data-member-status="approaching"]) .cqm-member-fill {
  box-shadow: inset 0 1px 1px rgba(255, 255, 255, .33), 0 0 12px rgba(239, 68, 68, .35);
}
.cqm-red-marker { inset-block: 14px 12px; }
.cqm-red-label {
  top: -1px; left: clamp(43px, var(--cqm-red-position), calc(100% - 43px));
  background: color-mix(in srgb, var(--cqm-member-line) 7%, var(--cqm-surface));
}
.cqm-track-scale { position: absolute; inset: auto 0 0; font-size: 9.5px; line-height: 1.15; color: var(--cqm-muted); }
.cqm-track-scale span:nth-child(2) { position: absolute; left: clamp(36px, var(--cqm-red-position), calc(100% - 36px)); transform: translateX(-50%); }
.cqm-track-scale span:last-child { float: right; }
.cqm-member-hint { margin-top: 10px; color: var(--cqm-muted); font-size: 12px; }
.cqm-sections { display: grid; grid-template-columns: minmax(0,1fr); gap: 12px; margin-top: 12px; }
.cqm-overview { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 12px; }
.cqm-donut-layout { display: grid; grid-template-columns: minmax(92px, 150px) minmax(0,1fr); align-items: center; gap: 12px; }
.cqm-donut { display: block; width: 100%; }
.cqm-donut circle[data-slice] { cursor: help; }
.cqm-donut circle[data-slice]:hover, .cqm-donut circle[data-slice]:focus { stroke-width: 8.4; outline: none; }
.cqm-donut-main { font-size: 16px; font-weight: 740; letter-spacing: -.75px; fill: var(--cqm-ink); }
.cqm-donut-sub { font-size: 5.1px; fill: var(--cqm-muted); }
.cqm-chart-note { min-height: 1.55em; color: var(--cqm-muted); font-size: 11.5px; overflow-wrap: anywhere; }
.cqm-legend { display: grid; gap: 4px; }
.cqm-legend-row, .cqm-labeled-key { display: flex; gap: 7px; align-items: center; min-width: 0; }
.cqm-legend-row { justify-content: space-between; }
.cqm-labeled-key { overflow-wrap: anywhere; }
.cqm-legend-row strong { flex-shrink: 0; }
.cqm-legend-pill { padding: 2px 8px; background: var(--cqm-neutral); border-radius: 999px; font-size: 11.5px; }
.cqm-legend-pill .cqm-key { border-radius: 50%; width: 7px; height: 7px; flex-basis: 7px; }
.cqm-alerts { display: grid; gap: 6px; margin-bottom: 8px; }
.cqm-alerts:empty { display: none; }
.cqm-alert {
  --cqm-alert-tone: var(--cqm-series-a);
  display: flex; align-items: baseline; gap: 7px; overflow-wrap: anywhere; font-size: 12px;
  padding: 6px 9px; border-radius: 8px;
  background: color-mix(in srgb, var(--cqm-alert-tone) 7%, var(--cqm-surface));
}
.cqm-alert.warning { --cqm-alert-tone: var(--cqm-residual); }
.cqm-alert.critical { --cqm-alert-tone: #ef4444; }
.cqm-alert strong { flex-shrink: 0; }
.cqm-alert strong::before { content: ""; display: inline-block; width: 6px; height: 6px; border-radius: 50%; margin-inline-end: 5px; background: var(--cqm-alert-tone); vertical-align: .12em; }
.cqm-alert-ok { padding: 10px; border-radius: 9px; font-size: 12px; background: var(--cqm-neutral); color: var(--cqm-muted); }
.cqm-alert-ok[data-safe="true"] { color: var(--cqm-positive); background: color-mix(in srgb, #10b981 8%, var(--cqm-surface)); }
.cqm-calibration-event { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--cqm-line); color: var(--cqm-muted); font-size: 11.5px; overflow-wrap: anywhere; }
.cqm-page .cqm-details { padding-block: 0; }
.cqm-details > summary { display: flex; align-items: center; gap: 8px; min-height: 49px; cursor: pointer; font-weight: 710; list-style: none; }
.cqm-details > summary::-webkit-details-marker { display: none; }
.cqm-details > summary svg { margin-left: auto; width: 16px; height: 16px; flex-shrink: 0; color: var(--cqm-muted); transition: transform .18s ease; }
.cqm-details > summary .cqm-badge { color: var(--cqm-muted); background: var(--cqm-neutral); }
.cqm-details[open] > summary { margin-bottom: 12px; border-bottom: 1px solid var(--cqm-line); }
.cqm-details[open] > summary svg { transform: rotate(180deg); }
.cqm-details[open] { padding-bottom: 18px; }
.cqm-details h3 { margin: 12px 0 4px; }
.cqm-footer { display: flex; justify-content: flex-end; margin-top: 12px; }
.cqm-footer .cqm-action { min-height: 33px; color: var(--cqm-muted); background: transparent; }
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
.cqm-trend-heading { align-items: center; }
.cqm-trend-heading h2 { margin-bottom: 3px; }
.cqm-trend-switch {
  display: inline-flex; gap: 3px; padding: 3px; background: var(--cqm-neutral);
  border: 1px solid var(--cqm-line); border-radius: 999px; max-width: 100%;
}
.cqm-trend-switch button {
  padding: 4px 9px; border: 1px solid transparent; border-radius: 999px;
  background: transparent; color: var(--cqm-muted); font-size: 11.5px; white-space: nowrap;
}
.cqm-trend-switch button[aria-pressed="true"] {
  background: var(--cqm-surface); color: var(--cqm-accent-ink);
  border-color: var(--cqm-line); box-shadow: var(--cqm-elevation);
}
.cqm-trend-host {
  position: relative; min-width: 0; border-radius: 14px; border: 1px solid var(--cqm-line);
  background: linear-gradient(180deg,color-mix(in srgb,var(--cqm-accent) 3%,var(--cqm-surface)),var(--cqm-surface));
}
.cqm-trend-host:has(.cqm-empty) { padding-inline: 12px; }
.cqm-chart {
  display: block; width: 100%; height: auto; touch-action: pan-y;
  --cqm-trend-reference: light-dark(#53688b,#a6afd3);
  --cqm-trend-danger: light-dark(#b91c1c,#fda4a4);
}
.cqm-chart text { fill: var(--cqm-muted); font: 10.5px system-ui,sans-serif; font-variant-numeric: tabular-nums; }
.cqm-chart .cqm-trend-grid { stroke: color-mix(in srgb,var(--cqm-ink) 12%,transparent); stroke-dasharray: 2 4; }
.cqm-chart .cqm-trend-hairline { stroke: color-mix(in srgb,var(--cqm-ink) 7%,transparent); }
.cqm-chart .cqm-trend-axis-title { font-weight: 700; }
.cqm-chart .cqm-trend-reference { stroke: var(--cqm-trend-reference); stroke-dasharray: 5 5; opacity: .66; }
.cqm-chart .cqm-trend-limit-glow { fill: var(--cqm-trend-danger); opacity: .07; }
.cqm-chart .cqm-trend-limit { stroke: var(--cqm-trend-danger); stroke-dasharray: 5 4; opacity: .82; }
.cqm-chart .cqm-trend-limit-pill {
  fill: color-mix(in srgb,var(--cqm-trend-danger) 8%,var(--cqm-surface));
  stroke: color-mix(in srgb,var(--cqm-trend-danger) 30%,transparent);
}
.cqm-chart .cqm-trend-limit-text { fill: var(--cqm-trend-danger); font-weight: 730; }
.cqm-chart [data-trend-series] {
  --cqm-trend-ink: light-dark(var(--cqm-trend-color),color-mix(in srgb,var(--cqm-trend-color) 80%,#fff));
}
.cqm-chart stop { stop-color: var(--cqm-trend-ink); }
.cqm-chart .cqm-trend-area-top { stop-opacity: .25; }
.cqm-page[data-theme-current="dark"] .cqm-trend-area-top { stop-opacity: .28; }
.cqm-chart .cqm-trend-curve { stroke: var(--cqm-trend-ink); }
.cqm-chart .cqm-trend-point { fill: var(--cqm-surface); stroke: var(--cqm-trend-ink); }
.cqm-chart .cqm-trend-focus {
  stroke: color-mix(in srgb,var(--cqm-ink) 44%,transparent); stroke-dasharray: 3 4; pointer-events: none;
}
.cqm-chart .cqm-trend-focus-dot {
  stroke: #fff; stroke-width: 1.7; filter: drop-shadow(0 0 3px color-mix(in srgb,var(--cqm-focus-color) 80%,transparent));
}
.cqm-trend-tooltip {
  position: absolute; z-index: 1; inset-block-start: 28px; width: min(230px,calc(100% - 14px));
  padding: 9px 10px; border-radius: 12px; border: 1px solid var(--cqm-line); pointer-events: none;
  color: var(--cqm-ink); background: color-mix(in srgb,var(--cqm-surface) 88%,transparent);
  box-shadow: 0 7px 22px -8px light-dark(rgba(15,23,42,.28),rgba(0,0,0,.65));
  backdrop-filter: blur(14px); font-size: 11.5px;
}
.cqm-trend-tooltip time { display: block; font-size: 12px; font-weight: 740; padding-bottom: 4px; }
.cqm-trend-tooltip-row {
  display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: center; gap: 5px; padding: 2px 0;
}
.cqm-trend-tooltip-row .cqm-labeled-key { overflow-wrap: anywhere; }
.cqm-trend-tooltip-row strong { white-space: nowrap; }
.cqm-trend-tooltip-row[data-over-limit="true"] strong { color: light-dark(#b91c1c,#fda4a4); }
.cqm-trend-tooltip-note { color: var(--cqm-muted); font-size: 11px; margin-top: 4px; }
.cqm-timeline-legend { display: flex; flex-wrap: wrap; gap: 6px 12px; margin-top: 9px; font-size: 11.5px; }
.cqm-timeline-legend .cqm-key { border-radius: 50%; }
.cqm-timeline-legend [data-trend-reference] .cqm-key {
  width: 12px; flex: 0 0 12px; height: 0; border-top: 2px dashed var(--cqm-muted); border-radius: 0;
}
@media (max-width: 560px) {
  .cqm-trend-tooltip { position: static; width: auto; margin: 0 7px 7px; }
  .cqm-chart text { font-size: 9.5px; }
}
.cqm-footnote { font-size: 12px; color: var(--cqm-muted); margin-top: 7px; }
@media (max-width: 820px) {
  .cqm-kpis { grid-template-columns: repeat(2,minmax(0,1fr)); }
}
@media (max-width: 710px) {
  .cqm-overview { grid-template-columns: minmax(0,1fr); }
}
@media (max-width: 560px) {
  .cqm-page .cqm-panel { padding: 13px 12px; }
  .cqm-page .cqm-details { padding-block: 0; }
  .cqm-page .cqm-details[open] { padding-bottom: 13px; }
  .cqm-header { margin-bottom: 15px; }
  .cqm-kpis, .cqm-overview { gap: 8px; }
  .cqm-member { padding: 10px; row-gap: 7px; }
  .cqm-member-context { display: block; margin-inline-start: 0; }
  .cqm-member-meta h3 { flex-basis: 100%; }
  .cqm-member-number { font-size: 22px; }
  .cqm-model-layout { grid-template-columns: minmax(0,1fr); }
  .cqm-device-table { min-width: 575px; }
  .cqm-model-table { min-width: 385px; }
}
@media (prefers-reduced-motion: reduce) {
  .cqm-page * { animation: none !important; transition: none !important; }
}

.cqm-primary-trend { margin-top: 12px; }
.cqm-history-select, .cqm-admin-input {
  font: inherit; color: var(--cqm-ink); background: var(--cqm-surface);
  border: 1px solid var(--cqm-line); border-radius: 8px; min-width: 0; padding: 6px 9px;
}
.cqm-history-select { border-radius: 999px; min-height: 36px; font-size: 12px; font-weight: 650; }
.cqm-history-banner, .cqm-auth-notice {
  margin: 0 0 10px; padding: 7px 10px; border-radius: 9px;
  background: var(--cqm-accent-bg); color: var(--cqm-accent-ink); font-size: 12px;
}
.cqm-history-banner { display: flex; flex-wrap: wrap; align-items: center; gap: 5px 12px; justify-content: space-between; }
.cqm-history-banner button { min-height: 28px; padding-block: 4px; }
.cqm-admin {
  width: min(850px, calc(100% - 24px)); max-width: none; max-height: calc(100% - 24px);
  margin: auto; padding: 0; border: 1px solid var(--cqm-line); border-radius: 16px;
  background: var(--cqm-surface); color: var(--cqm-ink);
  box-shadow: 0 16px 66px rgba(8,15,32,.25);
}
.cqm-admin::backdrop { background: rgba(8,15,32,.52); backdrop-filter: blur(4px); }
.cqm-admin-form { display: flex; flex-direction: column; max-height: min(760px, 90dvh); }
.cqm-admin-header, .cqm-admin-footer, .cqm-admin-default {
  display: flex; justify-content: space-between; align-items: center; gap: 8px 12px;
}
.cqm-admin-header, .cqm-admin-footer { padding: 12px 16px; }
.cqm-admin-header { border-bottom: 1px solid var(--cqm-line); }
.cqm-admin-header h2 { font-size: 19px; }
.cqm-admin-footer { border-top: 1px solid var(--cqm-line); flex-wrap: wrap; }
.cqm-admin-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-inline-start: auto; }
.cqm-admin-body { min-height: 0; overflow-y: auto; }
.cqm-admin-fields { margin: 0; padding: 12px 16px; border: 0; min-width: 0; }
.cqm-admin-default { padding: 9px 11px; border-radius: 9px; background: var(--cqm-neutral); font-size: 13px; font-weight: 700; }
.cqm-admin-default input { width: 76px; }
.cqm-admin-rows { margin-top: 10px; display: grid; gap: 7px; }
.cqm-admin-row { padding: 9px; border: 1px solid var(--cqm-line); border-radius: 9px; min-width: 0; }
.cqm-admin-device, .cqm-admin-edit { display: flex; gap: 5px 8px; align-items: center; flex-wrap: wrap; }
.cqm-admin-device { margin-bottom: 7px; font-size: 12px; }
.cqm-admin-device .cqm-code { color: var(--cqm-muted); overflow-wrap: anywhere; }
.cqm-admin-device .cqm-admin-delete { margin-inline-start: auto; min-height: 27px; padding: 4px 8px; }
.cqm-admin-delete[data-armed="true"] {
  border-color: transparent; background: #b91c1c; color: #fff;
}
.cqm-admin-edit { display: grid; grid-template-columns: minmax(0,1fr) minmax(90px,.54fr) minmax(0,1fr); }
.cqm-admin-edit label { display: grid; gap: 3px; font-size: 11px; color: var(--cqm-muted); }
.cqm-admin-edit input { width: 100%; font-size: 12px; }
.cqm-admin-status { font-size: 12px; color: var(--cqm-muted); }
.cqm-admin-status[data-tone="error"] { color: light-dark(#a52425,#fca5a5); }
.cqm-admin-status[data-tone="success"] { color: var(--cqm-positive); }
.cqm-admin-save { background: #2563eb; color: white; border-color: transparent; }
.cqm-admin-save:hover { background: #1d4ed8; }
@media (max-width: 560px) {
  .cqm-admin-header, .cqm-admin-footer, .cqm-admin-fields { padding-inline: 10px; }
  .cqm-admin-edit { grid-template-columns: minmax(0,1fr) minmax(0,1fr); }
  .cqm-admin-edit label:last-child { grid-column: 1 / -1; }
}

.cqm-page {
  --cqm-heat-0: rgba(15, 23, 42, 0.065);
  --cqm-heat-1: #bbf7d0; --cqm-heat-2: #4ade80; --cqm-heat-3: #16a34a; --cqm-heat-4: #14532d;
}
@media (prefers-color-scheme: dark) {
  .cqm-page:not([data-cqm-theme="light"]) {
    --cqm-heat-0: rgba(255, 255, 255, 0.06);
    --cqm-heat-1: #115e59; --cqm-heat-2: #b45309; --cqm-heat-3: #ea580c; --cqm-heat-4: #ef4444;
  }
}
.cqm-page[data-cqm-theme="dark"] {
  --cqm-heat-0: rgba(255, 255, 255, 0.06);
  --cqm-heat-1: #115e59; --cqm-heat-2: #b45309; --cqm-heat-3: #ea580c; --cqm-heat-4: #ef4444;
}
.cqm-activity { margin-top: 12px; }
.cqm-activity-tabs { display: inline-flex; gap: 2px; padding: 3px; background: var(--cqm-neutral); border-radius: 999px; }
.cqm-activity-tabs .cqm-action { min-height: 28px; font-size: 12px; border-color: transparent; background: transparent; }
.cqm-activity-tabs [aria-pressed="true"] {
  background: var(--cqm-surface); color: var(--cqm-accent-ink); border-color: var(--cqm-line);
}
.cqm-activity-layout[data-view="wide"] {
  display: grid; grid-template-columns: minmax(0, max-content) minmax(148px, 1fr); gap: 16px;
  align-items: start;
}
.cqm-activity-stats { display: grid; gap: 6px; margin: 0; }
.cqm-activity-stat { min-width: 0; background: var(--cqm-neutral); border-radius: 10px; padding: 7px 10px; }
.cqm-activity-stat dt { color: var(--cqm-muted); font-size: 11px; }
.cqm-activity-stat dd { margin: 2px 0 0; font-size: 13px; font-weight: 700; }
.cqm-activity-grids { display: grid; grid-template-columns: minmax(0, 1fr); min-width: 0; gap: 12px; }
@media (min-width: 900px) {
  [data-view="cards"] .cqm-activity-grids { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.cqm-activity-card { min-width: 0; border: 1px solid var(--cqm-line); border-radius: 12px; padding: 10px 11px; }
.cqm-activity-card-header { display: flex; align-items: center; justify-content: space-between; gap: 5px 8px; flex-wrap: wrap; margin-bottom: 8px; }
.cqm-activity-card-header h3 { display: flex; align-items: center; gap: 6px; margin: 0; font-size: 13px; overflow-wrap: anywhere; }
.cqm-activity-card-header .cqm-key { border-radius: 50%; }
.cqm-activity-pills { display: flex; flex-wrap: wrap; gap: 4px; font-size: 10px; }
.cqm-activity-pills > span { padding: 2px 6px; border-radius: 999px; background: var(--cqm-neutral); color: var(--cqm-muted); }
.cqm-activity-pills > span:first-child { color: var(--cqm-ink); font-weight: 700; }
.cqm-activity-scroll { overflow-x: auto; padding: 2px; margin: -2px; }
.cqm-activity-grid {
  display: grid; grid-template-columns: 44px repeat(24, minmax(8px, 15px)) 40px;
  gap: 3px; align-items: center; width: fit-content; max-width: 100%;
  font-variant-numeric: tabular-nums; font-size: 10px; line-height: 1.2;
}
.cqm-activity-row { display: grid; grid-column: 1 / -1; grid-template-columns: subgrid; align-items: center; }
[data-view="wide"] .cqm-activity-grid { grid-template-columns: 62px repeat(24, minmax(11px, 21px)) 46px; gap: 4px; }
.cqm-activity-axis, .cqm-activity-day { color: var(--cqm-muted); font-weight: 650; }
.cqm-activity-tick { text-align: center; font-size: 9px; }
.cqm-activity-day { white-space: nowrap; font-size: 9px; letter-spacing: -.015em; }
.cqm-activity-daily { text-align: end; font-weight: 700; }
.cqm-activity-daily[data-idle="true"] { color: var(--cqm-muted); font-weight: 500; }
.cqm-activity-cell, .cqm-activity-swatch { display: block; border: 0; }
.cqm-activity-cell { aspect-ratio: 1 / 1; width: 100%; border-radius: 3.5px; padding: 0; cursor: pointer; transition: transform .12s; }
.cqm-activity-cell:hover, .cqm-activity-cell:focus-visible { transform: scale(1.08); }
.cqm-activity-cell:focus-visible { outline: 2px solid var(--cqm-accent-ink); outline-offset: 1px; }
.cqm-activity-swatch { width: 12px; height: 12px; border-radius: 3px; }
.cqm-activity [data-heat-level="0"] { background: var(--cqm-heat-0); }
.cqm-activity [data-heat-level="1"] { background: var(--cqm-heat-1); }
.cqm-activity [data-heat-level="2"] { background: var(--cqm-heat-2); }
.cqm-activity [data-heat-level="3"] { background: var(--cqm-heat-3); }
.cqm-activity [data-heat-level="4"] { background: var(--cqm-heat-4); }
.cqm-activity-footer, .cqm-activity-legend { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; }
.cqm-activity-footer { justify-content: space-between; margin-top: 10px; color: var(--cqm-muted); font-size: 11px; }
.cqm-activity-legend > span, .cqm-activity-intensity { display: inline-flex; align-items: center; gap: 5px; }
.cqm-activity-tooltip {
  position: fixed; z-index: 15; width: max-content; max-width: min(285px, calc(100% - 16px));
  padding: 9px 12px; border: 1px solid var(--cqm-line); border-radius: 12px; pointer-events: none;
  background: var(--cqm-surface); background: color-mix(in srgb, var(--cqm-surface) 92%, transparent);
  backdrop-filter: blur(12px); box-shadow: 0 8px 26px rgba(12, 20, 38, .16);
  font-size: 12px; line-height: 1.5; overflow-wrap: anywhere;
}
.cqm-activity-tooltip header { display: flex; flex-wrap: wrap; gap: 3px 10px; align-items: center; }
.cqm-activity-tooltip p { margin-top: 3px; }
@media (max-width: 760px) {
  .cqm-activity-layout[data-view="wide"] { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .cqm-activity-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 639px) {
  .cqm-activity-card { padding: 7px; }
  .cqm-activity-grid, [data-view="wide"] .cqm-activity-grid {
    grid-template-columns: 33px repeat(24, minmax(8px, 1fr)) 34px; gap: 2px;
    width: 100%; min-width: 309px;
  }
  .cqm-activity-day span { display: block; }
}
</style>
</head>
<body>

<main class="cqm-page" id="dashboard-page">
 <div class="cqm-shell">
  <header class="cqm-header">
    <div class="cqm-identity">
      <span class="cqm-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18h16M6 14l4-5 4 3 4-7"/><path d="M15 5h3v3"/></svg></span>
      <div>
        <h1>Codex 成员周额度监控</h1>
        <p class="cqm-meta"><span id="source" class="cqm-source" hidden></span><span id="plan" hidden></span><span id="timestamp">等待读取数据</span></p>
      </div>
    </div>
    <div class="cqm-actions">
      <button type="button" class="cqm-action cqm-action-primary" id="copy-broadcast">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 5V4H6a2 2 0 0 0-2 2v10h1"/></svg>复制群播报
      </button>
      <button type="button" class="cqm-action" id="refresh" hidden>
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 0 0-14-5L3 9m0-5v5h5m-4 4a8 8 0 0 0 14 5l3-3m0 5v-5h-5"/></svg>刷新
      </button>
      <select id="history-week-select" class="cqm-history-select" aria-label="切换统计周期" hidden>
        <option value="">本周（实时）</option>
      </select>
      <button type="button" class="cqm-action" id="open-member-admin" hidden>成员管理</button>
      <button type="button" class="cqm-action cqm-action-icon" id="theme-toggle" aria-label="切换深色主题" title="切换深色主题">
        <svg data-cqm-icon="moon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20.6 15.2A8.7 8.7 0 0 1 8.8 3.4a9 9 0 1 0 11.8 11.8Z"/></svg>
        <svg data-cqm-icon="sun" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>
      </button>
    </div>
  </header>
  <p id="auth-notice" class="cqm-auth-notice" role="alert" hidden>登录已失效，请重新加载页面并登录后再试。</p>
  <p id="message" class="cqm-source-message" role="status"></p>
  <div id="history-banner" class="cqm-history-banner" hidden>
    <span id="history-label" role="status"></span>
    <button type="button" class="cqm-action" id="return-live-week">返回本周实时</button>
  </div>
  <p id="broadcast-status" class="cqm-copy-status" role="status"></p>
  <textarea id="broadcast-fallback" class="cqm-copy-fallback" aria-label="可手动复制的群播报" readonly hidden></textarea>
  <noscript><p class="cqm-panel">启用 JavaScript 以查看图表并读取本地 JSON。</p></noscript>
  <div class="cqm-kpis">
    <section class="cqm-panel cqm-kpi">
      <h2>全账号本周已用</h2>
      <div class="cqm-kpi-value cqm-number" id="weekly-used">—</div>
      <div class="cqm-bar" id="weekly-bar"></div>
      <p class="cqm-muted cqm-support"><span id="weekly-reset">重置倒计时 —</span><span id="week-progress">本周进度 —</span></p>
    </section>
    <section class="cqm-panel cqm-kpi">
      <h2>红线健康度</h2>
      <div id="member-health" class="cqm-number cqm-health" aria-live="polite">—</div>
      <p id="member-health-note" class="cqm-muted"></p>
    </section>
    <section class="cqm-panel cqm-kpi">
      <h2>单成员警戒红线</h2>
      <div class="cqm-kpi-value cqm-number" id="member-limit-kpi">25%</div>
      <p class="cqm-muted">占账号总周额度</p>
    </section>
    <section class="cqm-panel cqm-kpi">
      <h2>未统计端残差（Web / App）</h2>
      <div class="cqm-kpi-value cqm-number" id="residual">—</div>
      <p class="cqm-muted cqm-support"><span id="calibration" class="cqm-badge cqm-chip"></span><span id="residual-share">占已用 —</span></p>
    </section>
  </div>
  <section class="cqm-panel cqm-members" aria-labelledby="member-heading">
    <header class="cqm-section-heading">
      <h2 id="member-heading">各成员周额度消耗监控（25% 警告红线）</h2>
      <div class="cqm-member-controls">
        <label class="cqm-limit-control" for="member-limit">成员红线 (%)</label>
        <span class="cqm-stepper">
          <button type="button" id="decrease-limit" aria-label="降低成员红线"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M6 12h12"/></svg></button>
          <input id="member-limit" class="cqm-number" type="number" inputmode="decimal" min="5" max="100" step="any" value="25">
          <button type="button" id="increase-limit" aria-label="提高成员红线"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M6 12h12m-6-6v12"/></svg></button>
        </span>
      </div>
    </header>
    <p class="cqm-muted cqm-limit-note" id="member-limit-note" hidden>正在试算本页红线。</p>
    <div id="member-rows" class="cqm-member-rows"></div>
    <p id="single-member-hint" class="cqm-member-hint" hidden>其他成员运行安装脚本上报后，将自动在此按周消耗降序展示。</p>
    <p id="no-devices" class="cqm-empty" hidden>尚无成员用量。可导入 summary.json 查看。</p>
  </section>
  <section id="timeline-details" class="cqm-panel cqm-primary-trend" aria-labelledby="trend-heading">
      <header class="cqm-section-heading cqm-trend-heading">
        <div><h2 id="trend-heading">7 天并发趋势 <span id="timeline-count" class="cqm-badge cqm-number"></span></h2><p class="cqm-muted" id="trend-description">按各成员本周额度归一，虚线为账号官方周额度。</p></div>
        <div class="cqm-trend-switch" role="group" aria-label="趋势图显示方式">
          <button id="trend-cumulative" type="button" data-trend-mode="cumulative" aria-pressed="true" aria-controls="timeline">累计周额度曲线</button>
          <button id="trend-hourly" type="button" data-trend-mode="hourly" aria-pressed="false" aria-controls="timeline">分时并发曲线</button>
        </div>
      </header>
      <div id="timeline" class="cqm-trend-host"></div>
      <div id="timeline-legend" class="cqm-timeline-legend"></div>
      <p id="timeline-detail" class="cqm-footnote"></p>
  </section>

  <section id="activity-heatmap-panel" class="cqm-panel cqm-activity" aria-labelledby="activity-heading">
    <header class="cqm-section-heading">
      <div>
        <h2 id="activity-heading">本周活跃热力图（7 天 × 24 小时）</h2>
        <p class="cqm-footnote">每格 1 小时 · 悬停或点击查看时段强度与并发成员</p>
      </div>
      <div id="activity-tabs" class="cqm-activity-tabs" role="group" aria-label="热力图展示方式" hidden>
        <button type="button" class="cqm-action" data-activity-view="cards" aria-controls="activity-grids" aria-pressed="true">分成员卡片</button>
        <button type="button" class="cqm-action" data-activity-view="all" aria-controls="activity-grids" aria-pressed="false">全员汇总</button>
      </div>
    </header>
    <p id="activity-empty" class="cqm-empty" hidden>本周暂无分时活跃数据</p>
    <div id="activity-content" hidden>
      <div id="activity-layout" class="cqm-activity-layout">
        <div id="activity-grids" class="cqm-activity-grids"></div>
        <dl id="activity-stats" class="cqm-activity-stats" aria-live="polite" hidden></dl>
      </div>
      <div class="cqm-activity-footer">
        <div id="activity-legend" class="cqm-activity-legend" aria-label="活动强度图例"></div>
        <span>浅色：经典翠绿 · 深色：温感热力</span>
      </div>
    </div>
    <div id="activity-tooltip" class="cqm-activity-tooltip" role="tooltip" hidden></div>
  </section>
  <div class="cqm-sections">
    <div class="cqm-overview">
      <section class="cqm-panel">
        <header class="cqm-section-heading"><h2>已用周额度归因</h2></header>
        <div class="cqm-donut-layout"><div id="donut"></div><div id="device-legend" class="cqm-legend"></div></div>
        <p id="donut-note" class="cqm-chart-note"></p>
      </section>
      <section class="cqm-panel">
        <header class="cqm-section-heading"><h2>告警与校准动态</h2></header>
        <div id="alerts" class="cqm-alerts" aria-label="额度预警"></div>
        <p id="no-alerts" class="cqm-alert-ok" hidden>当前没有额度预警。</p>
        <p id="calibration-event" class="cqm-calibration-event"></p>
      </section>
    </div>
    <details id="model-details" class="cqm-panel cqm-details">
      <summary>模型消耗与缓存明细 <span id="model-count" class="cqm-badge cqm-number"></span><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg></summary>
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
    <details id="calibration-details" class="cqm-panel cqm-details">
      <summary>校准诊断</summary>
      <p id="calibration-note" class="cqm-muted cqm-kpi-note"></p>
      <p id="primary" class="cqm-muted"></p>
    </details>
  </div>
  <footer class="cqm-footer">
    <button type="button" class="cqm-action" id="import-json">
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15V3m-4 4 4-4 4 4M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/></svg><span id="pick">导入本地 JSON</span>
    </button>
    <input type="file" id="file" aria-label="选择本地 summary.json" accept=".json,application/json" hidden>
  </footer>
 </div>
 <dialog id="member-admin-modal" class="cqm-admin" aria-labelledby="member-admin-title" hidden>
   <form id="member-admin-form" class="cqm-admin-form">
     <header class="cqm-admin-header">
       <h2 id="member-admin-title">成员管理</h2>
       <button type="button" class="cqm-action cqm-action-icon" data-admin-close aria-label="关闭成员管理">×</button>
     </header>
     <div class="cqm-admin-body">
       <fieldset id="member-admin-fields" class="cqm-admin-fields" disabled>
         <label class="cqm-admin-default" for="member-admin-default-limit">默认单成员红线 (%)
           <input id="member-admin-default-limit" class="cqm-admin-input" type="number" min="1" max="100" step="1" required>
         </label>
         <div id="member-admin-rows" class="cqm-admin-rows"></div>
       </fieldset>
     </div>
     <footer class="cqm-admin-footer">
       <p id="member-admin-status" class="cqm-admin-status" role="status"></p>
       <div class="cqm-admin-actions">
         <button type="button" class="cqm-action" data-admin-close>取消</button>
         <button type="submit" id="member-admin-save" class="cqm-action cqm-admin-save" disabled>保存并立即生效</button>
       </div>
     </footer>
   </form>
 </dialog>
</main>

<script type="application/json" id="cqm-data">{"summary":{"account":{},"devices":[]},"api_url":"/api/summary","auto_refresh":true}</script>
<script>
(() => {
'use strict';

const get = (id) => document.getElementById(id);
const records = (items) => Array.isArray(items)
  ? items.filter((item) => item && typeof item === "object") : [];
const number = (value) => typeof value === "number" && Number.isFinite(value) ? value : null;
const percent = (value) => value == null ? "—" : value.toFixed(1) + "%";
const points = (value) => value == null ? "—" : "+" + value.toFixed(2) + "%";
const bounded = (value) => Math.max(0, Math.min(100, value));
const palette = [
  "var(--cqm-series-a)", "var(--cqm-series-b)", "var(--cqm-series-c)",
  "var(--cqm-series-d)", "#bb5480", "#776ab2", "#52823f", "#797452"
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
    gradient: "linear-gradient(90deg, #f97316 0%, #dc2626 50%, #b91c1c 100%)"
  };

  const stops = [
    [0, "#10b981"], [0.28, "#10b981"], [0.43, "#06b6d4"], [0.62, "#eab308"],
    [0.72, "#f59e0b"], [0.86, "#f97316"], [1, "#dc2626"]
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
  const ramp = stops.slice(1, index).filter(([position]) => position < ratio)
    .map(([position, color]) => color + " " + (position / ratio * 100).toFixed(2) + "%");
  return {hue, gradient: "linear-gradient(90deg, " + ["#10b981 0%", ...ramp, hue + " 100%"].join(", ") + ")"};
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


const activityLevels = ["无使用", "轻度", "中度", "较重", "重度"];
const activityWeekdays = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
const activityHours = Array.from({length: 24}, (_, hour) => String(hour).padStart(2, "0"));
const activityTicks = [0, 4, 8, 12, 16, 20, 23];
const activityDayKey = (date) => [date.getFullYear(), date.getMonth() + 1, date.getDate()]
  .map((part) => String(part).padStart(2, "0")).join("-");
let activitySelection = "cards";

function heatLevel(quotaPoints, costUsd) {
  if (costUsd <= 0) return 0;
  const value = quotaPoints ?? costUsd;
  const thresholds = quotaPoints === null ? [0.30, 0.90, 1.80] : [0.5, 1.5, 3.0];
  return 1 + thresholds.filter((threshold) => value >= threshold).length;
}

function buildActivityData(summary) {
  const window = summary.window || {};
  const from = stamp(window.start_epoch, window.start_iso)?.valueOf();
  const to = stamp(window.end_epoch, window.end_iso)?.valueOf();
  const buckets = records(summary.timeline).map((bucket) => ({
    time: stamp(bucket.bucket_epoch, bucket.bucket_iso)?.valueOf(), costs: bucket.by_device || {},
  })).filter(({time}) => Number.isFinite(time)
    && (!Number.isFinite(from) || time + 3600000 > from)
    && (!Number.isFinite(to) || time < to));
  if (!buckets.length) return null;

  const latest = buckets.reduce((time, bucket) => Math.max(time, bucket.time), -Infinity);
  const anchor = new Date(Number.isFinite(from) ? from : latest);
  anchor.setHours(12, 0, 0, 0);
  if (!Number.isFinite(from)) anchor.setDate(anchor.getDate() - 6);
  const days = Array.from({length: 7}, (_, index) => {
    const date = new Date(anchor);
    date.setDate(anchor.getDate() + index);
    const key = activityDayKey(date);
    return {key, short: key.slice(5).replace("-", "/"), weekday: activityWeekdays[date.getDay()]};
  });
  const dayIndexes = new Map(days.map((day, index) => [day.key, index]));
  for (const bucket of buckets) {
    const date = new Date(bucket.time);
    const key = activityDayKey(date);
    // An hourly bucket can straddle the start, or fall on a partial eighth local date.
    const day = dayIndexes.get(key) ?? (key < days[0].key ? 0 : 6);
    bucket.index = day * 24 + date.getHours();
  }

  const coefficient = number(summary.calibration?.usd_per_percent);
  const combined = Array.from({length: 168}, () => ({costUsd: 0, quotaPoints: 0, activeMembers: []}));
  const members = records(summary.devices).filter((member) => member.id != null || member.device_id != null)
    .map((member, index) => {
      const name = memberName({...member, id: member.id ?? member.device_id});
      const ids = [...new Set([member.id, member.device_id].filter((id) => id != null).map(String))];
      const costs = Array(168).fill(0);
      for (const bucket of buckets) {
        // An alias identifies the same device. Count a cost once when both IDs are present.
        const cost = ids.map((id) => number(bucket.costs[id])).find((value) => value > 0);
        costs[bucket.index] += cost ?? 0;
      }
      const total = costs.reduce((sum, cost) => sum + cost, 0);
      const quota = number(member.quota_points_used);
      const scale = total > 0 && quota !== null ? Math.max(0, quota) / total : coefficient > 0 ? 1 / coefficient : null;
      const cells = costs.map((costUsd, index) => {
        const quotaPoints = costUsd === 0 ? 0 : scale === null ? null : costUsd * scale;
        const activeMembers = costUsd > 0 ? [name] : [];
        const cell = combined[index];
        cell.costUsd += costUsd;
        cell.quotaPoints = cell.quotaPoints === null || quotaPoints === null ? null : cell.quotaPoints + quotaPoints;
        cell.activeMembers.push(...activeMembers);
        return {costUsd, quotaPoints, activeMembers};
      });
      return {name, color: deviceColor(index), quota, cells};
    });
  members.sort((a, b) => (b.quota ?? -1) - (a.quota ?? -1));
  return members.length ? {days, members, all: {name: "全员汇总", cells: combined}} : null;
}

function activitySwatch(level) {
  const swatch = element("i", null, "cqm-activity-swatch");
  swatch.dataset.heatLevel = level;
  swatch.setAttribute("aria-hidden", "true");
  return swatch;
}

function activitySlot(day, slot) {
  const hour = activityHours[slot];
  return day.short + "（" + day.weekday + "）" + hour + ":00–" + hour + ":59";
}

function activityAmounts(cell) {
  return "折合周额度 " + (cell.quotaPoints === null ? "待校准" : "+" + cell.quotaPoints.toFixed(2) + "%")
    + " · 等价成本 " + money(cell.costUsd);
}

function showActivityTooltip(button, title, level, cell, combined) {
  const tooltip = get("activity-tooltip");
  const intensity = element("span", activityLevels[level], "cqm-activity-intensity");
  intensity.prepend(activitySwatch(level));
  const heading = element("header");
  heading.append(element("strong", title), intensity);
  tooltip.replaceChildren(heading, element("p", activityAmounts(cell)));
  if (combined && cell.activeMembers.length) {
    const label = cell.activeMembers.length > 1 ? "并发成员：" : "活跃成员：";
    tooltip.append(element("p", label + cell.activeMembers.join("、"), "cqm-muted"));
  }
  tooltip.hidden = false;
  const bounds = button.getBoundingClientRect();
  const left = Math.min(innerWidth - tooltip.offsetWidth - 8, bounds.left + (bounds.width - tooltip.offsetWidth) / 2);
  const above = bounds.top - tooltip.offsetHeight - 7;
  const top = above >= 8 ? above : Math.min(bounds.bottom + 7, innerHeight - tooltip.offsetHeight - 8);
  tooltip.style.left = Math.max(8, left) + "px";
  tooltip.style.top = Math.max(8, top) + "px";
}

function activityDailyTotals(cells) {
  const totals = Array.from({length: 7}, (_, day) => {
    const hours = cells.slice(day * 24, (day + 1) * 24);
    return hours.some((cell) => cell.quotaPoints === null) ? null
      : hours.reduce((sum, cell) => sum + cell.quotaPoints, 0);
  });
  if (totals.includes(null)) return totals;
  // Keep the displayed daily tenths additive with the displayed weekly total.
  const tenths = totals.map((value) => Math.floor(value * 10));
  const rounded = Math.round(totals.reduce((sum, value) => sum + value, 0) * 10);
  const remaining = rounded - tenths.reduce((sum, value) => sum + value, 0);
  const ranked = totals.map((value, day) => ({day, fraction: value * 10 - tenths[day]}))
    .sort((a, b) => b.fraction - a.fraction);
  for (const {day} of ranked.slice(0, remaining)) tenths[day]++;
  return tenths.map((value) => value / 10);
}

function renderActivityGrid(days, item, {cards, combined}) {
  const card = element("article", null, "cqm-activity-card");
  if (!combined) {
    const header = element("header", null, "cqm-activity-card-header");
    const name = element("h3", item.name);
    name.prepend(key(item.color));
    header.append(name);
    if (cards) {
      const {activeDays, heavyHours} = activityStats(days, item.cells);
      const pills = element("div", null, "cqm-activity-pills");
      pills.append(element("span", percent(item.quota)), element("span", "活跃 " + activeDays + "/7 天"),
        element("span", "重度 " + heavyHours + "h"));
      header.append(pills);
    }
    card.append(header);
  }
  const table = element("div", null, "cqm-activity-grid");
  table.setAttribute("role", "table");
  table.setAttribute("aria-label", item.name + " 7 天活跃热力图");
  table.setAttribute("aria-colcount", "26");
  const makeRow = () => {
    const row = element("div", null, "cqm-activity-row");
    row.setAttribute("role", "row");
    table.append(row);
    return row;
  };
  const axis = makeRow();
  const axisCell = (text, column, className) => {
    const cell = element("span", text, className);
    cell.style.gridColumn = column;
    cell.setAttribute("role", "columnheader");
    cell.setAttribute("aria-colindex", column);
    axis.append(cell);
  };
  axisCell("星期", 1, "cqm-activity-axis");
  for (const hour of activityTicks) axisCell(activityHours[hour], hour + 2, "cqm-activity-axis cqm-activity-tick");
  axisCell("日计", 26, "cqm-activity-axis cqm-activity-daily");
  const buttons = [];
  const dailyTotals = activityDailyTotals(item.cells);
  const hide = () => { get("activity-tooltip").hidden = true; };
  let currentButton;
  days.forEach((day, dayIndex) => {
    const row = makeRow();
    const header = element("div", day.weekday + " ", "cqm-activity-day");
    header.setAttribute("role", "rowheader");
    header.append(element("span", day.short));
    row.append(header);
    const first = dayIndex * 24;
    const cells = item.cells.slice(first, first + 24);
    cells.forEach((cell, slot) => {
      const level = heatLevel(cell.quotaPoints, cell.costUsd);
      const title = activitySlot(day, slot);
      const button = element("button", null, "cqm-activity-cell");
      button.type = "button";
      button.dataset.heatLevel = level;
      button.tabIndex = buttons.length ? -1 : 0;
      currentButton ??= button;
      button.setAttribute("aria-label", title + "，" + activityLevels[level] + "，" + activityAmounts(cell));
      const show = () => showActivityTooltip(button, title, level, cell, combined);
      button.addEventListener("pointerenter", (event) => { if (event.pointerType === "mouse") show(); });
      button.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") hide(); });
      button.addEventListener("focus", () => {
        currentButton.tabIndex = -1;
        currentButton = button;
        button.tabIndex = 0;
        show();
      });
      button.addEventListener("blur", hide);
      button.addEventListener("click", show);
      button.addEventListener("keydown", (event) => {
        const delta = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -24, ArrowDown: 24}[event.key];
        if (event.key === "Escape") hide();
        if (delta === undefined) return;
        event.preventDefault();
        if ((delta === -1 && slot === 0) || (delta === 1 && slot === 23)) return;
        buttons[first + slot + delta]?.focus();
      });
      const tile = element("div");
      tile.setAttribute("role", "cell");
      tile.append(button);
      row.append(tile);
      buttons.push(button);
    });
    const daily = element("div", percent(dailyTotals[dayIndex]), "cqm-activity-daily");
    daily.setAttribute("role", "cell");
    daily.dataset.idle = String(cells.every((cell) => cell.costUsd === 0));
    row.append(daily);
  });
  const scroll = element("div", null, "cqm-activity-scroll");
  scroll.append(table);
  scroll.addEventListener("scroll", hide, {passive: true});
  card.append(scroll);
  return card;
}

function activityStats(days, cells) {
  const active = cells.filter((cell) => cell.costUsd > 0);
  const byCost = active.some((cell) => cell.quotaPoints === null);
  const metric = (cell) => byCost ? cell.costUsd : cell.quotaPoints;
  const peak = active.reduce((max, cell) => !max || metric(cell) > metric(max) ? cell : max, null);
  const index = cells.indexOf(peak);
  const activeDays = new Set(cells.flatMap((cell, i) => cell.costUsd > 0 ? [Math.floor(i / 24)] : [])).size;
  return {activeDays, activeHours: active.length, heavyHours: active.filter((cell) => heatLevel(cell.quotaPoints, cell.costUsd) === 4).length,
    peakText: peak ? days[Math.floor(index / 24)].weekday + " " + activityHours[index % 24] + ":00" : "—"};
}

function renderActivityStats(days, cells) {
  const {activeDays, activeHours, heavyHours, peakText} = activityStats(days, cells);
  const stats = [
    ["活跃天数", activeDays + " / 7 天"],
    ["活跃小时", activeHours + " / 168 h"],
    ["重度时段", heavyHours + " h"],
    ["峰值时段", peakText],
  ];
  get("activity-stats").replaceChildren(...stats.map(([label, value]) => {
    const stat = element("div", null, "cqm-activity-stat cqm-number");
    stat.append(element("dt", label), element("dd", value));
    return stat;
  }));
}

function renderActivity(summary) {
  const data = buildActivityData(summary);
  const host = get("activity-grids");
  const tabs = get("activity-tabs");
  const stats = get("activity-stats");
  get("activity-content").hidden = !data;
  get("activity-empty").hidden = Boolean(data);
  get("activity-tooltip").hidden = true;
  const multiple = data?.members.length > 1;
  tabs.hidden = !multiple;
  if (!data) {
    host.replaceChildren();
    return;
  }
  const {days, members, all} = data;
  const legend = get("activity-legend");
  if (!legend.childElementCount) {
    activityLevels.forEach((name, level) => {
      const label = element("span", name);
      label.prepend(activitySwatch(level));
      legend.append(label);
    });
  }
  const show = (view) => {
    if (multiple) activitySelection = view;
    get("activity-tooltip").hidden = true;
    for (const button of tabs.children) button.setAttribute("aria-pressed", String(button.dataset.activityView === view));
    const cards = view === "cards";
    const combined = view === "all";
    get("activity-layout").dataset.view = cards ? "cards" : "wide";
    stats.hidden = cards;
    if (!cards) renderActivityStats(days, (combined ? all : members[0]).cells);
    host.replaceChildren(...(combined ? [all] : members).map((item) => renderActivityGrid(days, item, {cards, combined})));
  };
  for (const button of tabs.children) button.onclick = () => show(button.dataset.activityView);
  show(multiple ? activitySelection : "single");
}

function initActivityTooltip() {
  const tooltip = get("activity-tooltip");
  const dismiss = () => { tooltip.hidden = true; };
  document.addEventListener("pointerdown", (event) => {
    if (!event.target.closest(".cqm-activity-cell")) dismiss();
  });
  addEventListener("resize", dismiss);
  addEventListener("scroll", dismiss, {passive: true});
}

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

function renderAlerts(items, safe, shownLimit) {
  const labels = {critical: "严重", warning: "预警", info: "提示"};
  const alerts = records(items).map((alert) => {
    const level = Object.prototype.hasOwnProperty.call(labels, alert.level) ? alert.level : "info";
    const node = element("div", null, "cqm-alert " + level);
    node.append(element("strong", labels[level]), element("span", alert.message || alert.code || "额度提醒"));
    if (alert.code) node.title = alert.code;
    return node;
  });
  get("alerts").replaceChildren(...alerts);
  const empty = get("no-alerts");
  empty.hidden = alerts.length > 0;
  empty.dataset.safe = String(safe);
  empty.textContent = safe ? "一切正常 · 全员处于 " + limitText(shownLimit) + " 红线内" : "当前没有额度预警。";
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
  get("calibration-event").textContent = detail.textContent;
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
  chart.append(svg("circle", {cx: 50, cy: 50, r: 38, fill: "none", stroke: "var(--cqm-remaining)", "stroke-width": 7}));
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
    const gap = span < 4 || span >= 99.9 ? 0 : 2.6;
    const ring = svg("circle", {
      cx: 50, cy: 50, r: 38, fill: "none", stroke: part.color, "stroke-width": 7,
      pathLength: 100, transform: "rotate(-90 50 50)",
      "stroke-linecap": gap ? "round" : "butt", "stroke-dasharray": (span - gap) + " " + (100 - span + gap), "stroke-dashoffset": -offset,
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
    svg("text", {x: 50, y: 53, "text-anchor": "middle", class: "cqm-donut-main"}, percent(used)),
    svg("text", {x: 50, y: 63, "text-anchor": "middle", class: "cqm-donut-sub"}, "账号周额度已用")
  );
  get("donut").replaceChildren(chart);
  get("device-legend").replaceChildren(...parts.map((part) => {
    const entry = element("div", null, "cqm-legend-row cqm-legend-pill");
    entry.append(label(part.name, part.color), element("strong", part.share === null ? "—" : part.share.toFixed(2) + "%", "cqm-number"));
    return entry;
  }));
}

function renderModels(models) {
  get("model-count").textContent = models.length + " 个模型";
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

// Fritsch–Carlson tangent limiter preserves the extrema of each sampled interval.
function monotonePath(points) {
  if (!points.length) return "";
  let path = "M " + points[0].join(" ");
  const widths = points.slice(1).map(([x], i) => x - points[i][0]);
  const slopes = widths.map((width, i) => (points[i + 1][1] - points[i][1]) / width);
  const tangent = points.map((_, i) => {
    if (i === 0) return slopes[0] || 0;
    if (i === slopes.length) return slopes[i - 1];
    const before = slopes[i - 1], after = slopes[i];
    return before * after > 0 ? (before + after) / 2 : 0;
  });
  slopes.forEach((slope, i) => {
    if (!slope) { tangent[i] = tangent[i + 1] = 0; return; }
    const magnitude = Math.hypot(tangent[i] / slope, tangent[i + 1] / slope);
    if (magnitude > 3) { tangent[i] *= 3 / magnitude; tangent[i + 1] *= 3 / magnitude; }
  });
  widths.forEach((width, i) => {
    const [x0, y0] = points[i], [x1, y1] = points[i + 1], third = width / 3;
    path += " C " + [x0 + third, y0 + third * tangent[i], x1 - third, y1 - third * tangent[i + 1], x1, y1].join(" ");
  });
  return path;
}

function buildTrendData(summary) {
  const buckets = new Map();
  for (const bucket of records(summary.timeline)) {
    const timestamp = stamp(bucket.bucket_epoch, bucket.bucket_iso)?.valueOf();
    if (Number.isFinite(timestamp)) buckets.set(timestamp, bucket);
  }
  const times = [...buckets.keys()].sort((a, b) => a - b);
  const series = new Map();
  records(summary.devices).forEach((member, index) => {
    const id = member.id ?? member.device_id;
    if (id != null && member.window_aligned !== false) {
      const quota = number(member.quota_points_used);
      series.set(String(id), {name: memberName(member), color: deviceColor(index), quota: quota === null ? null : Math.max(0, quota)});
    }
  });
  // Reuse member colors even when an older summary has hourly data for an unlisted device.
  const unusedColorsFrom = records(summary.devices).length;
  let extra = 0;
  const other = Symbol("unattributed hourly cost");
  const data = times.map((time) => {
    const bucket = buckets.get(time);
    const costs = new Map();
    for (const [id, rawCost] of Object.entries(bucket.by_device || {})) {
      const cost = Math.max(0, number(rawCost) ?? 0);
      if (!cost) continue;
      if (!series.has(id)) series.set(id, {name: id, color: deviceColor(unusedColorsFrom + extra++), quota: null});
      costs.set(id, cost);
    }
    const listed = [...costs.values()].reduce((sum, cost) => sum + cost, 0);
    const unattributed = (number(bucket.total_cost_usd) ?? 0) - listed;
    const solo = costs.size === 1 && unattributed <= 1e-6;
    if (unattributed > 1e-6) {
      costs.set(other, unattributed);
      if (!series.has(other)) series.set(other, {name: "未列成员成本", color: "var(--cqm-unknown)", quota: null});
    }
    const official = number(bucket.secondary_used_percent);
    return {time, costs, official: official === null ? null : bounded(official), solo};
  });
  const coefficient = number(summary.calibration?.usd_per_percent);
  const lines = [];
  for (const [id, member] of series) {
    const hourly = data.map(({costs}) => costs.get(id) ?? 0);
    const sum = hourly.reduce((total, cost) => total + cost, 0);
    if (sum === 0 && !(member.quota > 0)) continue;
    let running = 0;
    const cumulative = hourly.map((cost, i) => {
      running += cost;
      if (member.quota !== null && i === hourly.length - 1) return member.quota;
      if (sum > 0 && member.quota !== null) return running / sum * member.quota;
      // A known end value without per-hour samples has no attributable history.
      if (sum === 0 && member.quota > 0) return null;
      return coefficient > 0 && id !== other ? running / coefficient : null;
    });
    lines.push({...member, hourly, cumulative});
  }
  return {data, lines};
}

function trendMeasure(host, data, lines, limit, cumulative, origin) {
  const width = Math.max(250, host.clientWidth);
  const height = width < 480 ? 269 : 319;
  const left = cumulative ? 38 : 45, right = width - (cumulative ? 14 : 40);
  const top = 42, bottom = height - 36;
  const first = origin ?? data[0].time;
  const last = data.at(-1).time;
  const highestMember = lines.reduce((max, series) =>
    series[trendMode].reduce((highest, value) => Math.max(highest, value ?? 0), max), 0);
  const maxValue = cumulative ? data.reduce((max, {official}) => Math.max(max, official ?? 0), highestMember) : highestMember;
  const paddedCost = Math.max(0.25, maxValue * 1.16);
  const costUnit = 10 ** Math.floor(Math.log10(paddedCost));
  const costCeiling = Math.ceil(paddedCost / costUnit * 4) / 4 * costUnit;
  const ceiling = cumulative ? Math.max(30, limit * 1.25, maxValue * 1.1) : costCeiling;
  const x = (time) => first === last ? (left + right) / 2 : left + (time - first) / (last - first) * (right - left);
  const y = (value) => bottom - value / ceiling * (bottom - top);
  const officialY = cumulative ? y : (value) => bottom - value / 100 * (bottom - top);
  return {width, height, left, right, top, bottom, first, last, x, y, officialY, ceiling};
}

function drawTrendAxes(chart, layout, cumulative) {
  const {left, right, top, bottom, first, last, x, y, ceiling, width} = layout;
  chart.append(svg("text", {x: left, y: 18, class: "cqm-trend-axis-title"}, cumulative ? "周额度 (%)" : "小时加权成本 ($/h)"));
  if (!cumulative) {
    chart.append(svg("text", {x: right, y: 18, "text-anchor": "end", class: "cqm-trend-axis-title"}, "官方周额度 (%)"));
  }
  const step = cumulative ? Math.max(5, Math.round(ceiling / 20) * 5) : ceiling / 4;
  for (let tick = 0; tick <= Math.floor(ceiling / step + 1e-9); tick++) {
    const at = step * tick;
    const position = y(at);
    const value = at.toLocaleString("en-US", {maximumFractionDigits: cumulative ? 0 : 2});
    chart.append(
      svg("line", {x1: left, x2: right, y1: position, y2: position, class: "cqm-trend-grid"}),
      svg("text", {x: left - 6, y: position + 3, "text-anchor": "end"}, value + (cumulative ? "%" : ""))
    );
    if (!cumulative) chart.append(svg("text", {x: right + 6, y: position + 3}, String(tick * 25) + "%"));
  }
  const hour = 3600000;
  const firstHour = Math.ceil(first / hour) * hour;
  const lastHour = Math.floor(last / hour) * hour;
  const hours = Math.max(1, Math.round((lastHour - firstHour) / hour) + 1);
  const goal = width < 480 ? 3 : Math.min(6, Math.max(4, Math.floor(width / 150)));
  const count = Math.min(goal, hours);
  for (let tick = 0; tick < count; tick++) {
    const fraction = count === 1 ? 0.5 : tick / (count - 1);
    const time = count === 1 ? first : firstHour + Math.round(fraction * (hours - 1)) * hour;
    const position = Math.max(left, Math.min(right, x(time)));
    const anchor = count === 1 ? "middle" : tick === 0 ? "start" : tick === count - 1 ? "end" : "middle";
    if (tick > 0 && tick < count - 1 && (position - left < 54 || right - position < 54)) continue;
    chart.append(
      svg("line", {x1: position, x2: position, y1: top, y2: bottom, class: "cqm-trend-hairline"}),
      svg("text", {x: position, y: bottom + 25, "text-anchor": anchor}, dateText(new Date(time)))
    );
  }
}

function drawTrendThreshold(chart, {left, right, y}, limit) {
  const at = y(limit);
  const pillWidth = 94;
  chart.append(
    svg("rect", {x: left, y: at - 5, width: right - left, height: 10, class: "cqm-trend-limit-glow"}),
    svg("line", {x1: left, x2: right, y1: at, y2: at, class: "cqm-trend-limit", "data-trend-threshold": "",
      "data-limit": limit}),
    svg("rect", {x: right - pillWidth, y: at - 20, width: pillWidth, height: 16, rx: 8, class: "cqm-trend-limit-pill"}),
    svg("text", {x: right - 6, y: at - 8, "text-anchor": "end", class: "cqm-trend-limit-text", "data-trend-limit-label": ""},
      limitText(limit) + " 成员红线")
  );
}

function drawTrendSeries(chart, layout, data, lines, cumulative, origin) {
  const {x, y, officialY, bottom} = layout;
  const defs = svg("defs");
  const underlays = svg("g", {"aria-hidden": "true"});
  const traces = svg("g", {"aria-hidden": "true"});
  chart.append(defs, underlays, traces);
  const draw = (values, transform, group, className, index = null, initial = false) => {
    let points = initial ? [[x(origin), y(0)]] : [];
    const flush = () => {
      if (!points.length) return;
      const path = monotonePath(points);
      if (index !== null && points.length > 1) {
        const area = path + " L " + points.at(-1)[0] + " " + bottom + " L " + points[0][0] + " " + bottom + " Z";
        const gradientId = "cqm-trend-area-" + index + "-" + underlays.children.length;
        const gradient = svg("linearGradient", {id: gradientId, x1: "0%", x2: "0%", y1: "0%", y2: "100%",
          "data-trend-series": ""});
        gradient.style.setProperty("--cqm-trend-color", lines[index].color);
        gradient.append(svg("stop", {offset: "0%", class: "cqm-trend-area-top"}),
          svg("stop", {offset: "55%", "stop-opacity": 0.08}), svg("stop", {offset: "100%", "stop-opacity": 0}));
        defs.append(gradient);
        underlays.append(svg("path", {d: area, fill: "url(#" + gradientId + ")", "data-trend-area": ""}));
      }
      group.append(svg("path", {d: path, fill: "none", class: className, "stroke-width": index === null ? 1.5 : 2.35,
        "stroke-linecap": "round", "stroke-linejoin": "round", "data-trend-curve": index === null ? "official" : index}));
      const stride = Math.max(1, Math.ceil(points.length / 15));
      for (let i = 0; i < points.length; i++) {
        if (i !== points.length - 1 && i % stride) continue;
        const [cx, cy] = points[i];
        group.append(svg("circle", {cx, cy, r: index === null ? 1.8 : 2.35,
          class: index === null ? "" : "cqm-trend-point", fill: index === null ? "var(--cqm-trend-reference)" : "",
          "stroke-width": 1.15}));
      }
      points = [];
    };
    values.forEach((value, i) => {
      if (value === null) flush();
      else points.push([x(data[i].time), transform(value)]);
    });
    flush();
  };
  lines.forEach((series, index) => {
    const group = svg("g", {"data-trend-series": ""});
    group.style.setProperty("--cqm-trend-color", series.color);
    traces.append(group);
    const values = series[trendMode];
    draw(values, y, group, "cqm-trend-curve", index, cumulative && origin !== null && values[0] !== null);
  });
  draw(data.map(({official}) => official), officialY, traces, "cqm-trend-reference");
}

function bindTrendInteraction(chart, host, layout, data, lines, cumulative, limit) {
  const {width, left, right, top, bottom, x, y, officialY} = layout;
  const focus = svg("g", {"data-trend-crosshair": "", "aria-hidden": "true", display: "none"});
  const line = svg("line", {y1: top, y2: bottom, class: "cqm-trend-focus"});
  focus.append(line);
  chart.append(focus);
  const tooltip = element("div", null, "cqm-trend-tooltip");
  tooltip.id = "trend-tooltip";
  tooltip.setAttribute("role", "status");
  tooltip.hidden = true;
  host.append(tooltip);
  let index = -1;
  function show(next) {
    if (index === next && !tooltip.hidden) return;
    index = next;
    const {time, official, solo} = data[index];
    trendSelectedTime = time;
    const position = x(time);
    line.setAttribute("x1", position);
    line.setAttribute("x2", position);
    focus.replaceChildren(line);
    focus.removeAttribute("display");
    const addDot = (value, color, transform) => {
      if (value === null) return;
      const marker = svg("circle", {cx: position, cy: transform(value), r: 4.2, class: "cqm-trend-focus-dot", fill: color});
      marker.style.setProperty("--cqm-focus-color", color);
      focus.append(marker);
    };
    const timestamp = element("time", dateText(new Date(time)));
    timestamp.dateTime = new Date(time).toISOString();
    tooltip.replaceChildren(timestamp);
    for (const series of lines) {
      const value = series[trendMode][index];
      const reached = series.cumulative[index] !== null && series.cumulative[index] >= limit;
      addDot(value, series.color, y);
      const row = element("div", null, "cqm-trend-tooltip-row");
      if (reached) row.setAttribute("data-over-limit", "true");
      const display = cumulative ? percent(value) : money(value);
      row.append(label(series.name, series.color), element("strong", display + (reached ? " · 红线" : "")));
      tooltip.append(row);
    }
    addDot(official, "var(--cqm-muted)", officialY);
    const ref = element("div", null, "cqm-trend-tooltip-row");
    ref.append(label("官方周额度", "var(--cqm-muted)"), element("strong", percent(official)));
    tooltip.append(ref);
    if (!cumulative && solo) tooltip.append(element("p", "仅一位成员有用量记录", "cqm-trend-tooltip-note"));
    const size = Math.min(230, width - 14);
    tooltip.style.left = Math.max(7, Math.min(width - size - 7,
      position + size + 14 <= width ? position + 12 : position - size - 12)) + "px";
    tooltip.hidden = false;
  }
  function hide() {
    tooltip.hidden = true;
    focus.setAttribute("display", "none");
    trendSelectedTime = null;
  }
  function snap(event) {
    const bounds = chart.getBoundingClientRect();
    if (!bounds.width) return;
    const position = (event.clientX - bounds.left) * width / bounds.width;
    if (position < left - 10 || position > right + 10) return;
    let closest = 0;
    for (let i = 1; i < data.length; i++) {
      if (Math.abs(x(data[i].time) - position) < Math.abs(x(data[closest].time) - position)) closest = i;
    }
    show(closest);
  }
  chart.addEventListener("pointermove", snap);
  chart.addEventListener("pointerdown", snap);
  chart.addEventListener("pointerleave", (event) => { if (event.pointerType !== "touch") hide(); });
  chart.addEventListener("focus", () => { if (tooltip.hidden) show(index < 0 ? data.length - 1 : index); });
  chart.addEventListener("blur", hide);
  chart.addEventListener("keydown", (event) => {
    const last = data.length - 1;
    const destinations = {ArrowLeft: Math.max(0, index - 1), ArrowRight: Math.min(last, index + 1), Home: 0, End: last};
    if (event.key === "Escape") hide();
    if (!Object.prototype.hasOwnProperty.call(destinations, event.key)) return;
    event.preventDefault();
    show(destinations[event.key]);
  });
  const selected = data.findIndex(({time}) => time === trendSelectedTime);
  if (selected >= 0) show(selected);
}

function renderTimeline(summary) {
  const host = get("timeline");
  const legend = get("timeline-legend");
  const detail = get("timeline-detail");
  const items = records(summary.timeline);
  get("timeline-count").textContent = items.length + " 个时段";
  timelineWidth = host.clientWidth;
  const {data, lines} = buildTrendData(summary);
  legend.replaceChildren();
  detail.textContent = "";
  const cumulative = trendMode === "cumulative";
  get("trend-description").textContent = cumulative ? "按各成员本周额度归一，虚线为账号官方周额度。"
    : "每条曲线代表一位成员的单小时加权成本，右轴显示账号官方周额度。";
  if (!data.length) {
    host.replaceChildren(element("p", "暂无 7 天分时趋势样本", "cqm-empty"));
    return;
  }
  const limit = limitOverride ?? defaultMemberLimit(summary.account);
  const start = number(summary.window?.start_epoch);
  const first = data[0].time;
  let origin = null;
  if (cumulative && start !== null && start * 1000 < first) origin = start * 1000;
  if (cumulative && data.length === 1 && origin === null) origin = first - 3600000;

  const layout = trendMeasure(host, data, lines, limit, cumulative, origin);
  const chart = svg("svg", {viewBox: "0 0 " + layout.width + " " + layout.height, class: "cqm-chart",
    role: "group", tabindex: 0, "aria-describedby": "timeline-detail",
    "aria-label": cumulative ? "成员累计周额度曲线" : "成员分时并发曲线"});
  drawTrendAxes(chart, layout, cumulative);
  drawTrendSeries(chart, layout, data, lines, cumulative, origin);
  if (cumulative) drawTrendThreshold(chart, layout, limit);
  if (!cumulative && data.some(({solo}) => solo)) {
    for (const point of data.filter(({solo}) => solo)) {
      chart.append(svg("circle", {cx: layout.x(point.time), cy: layout.bottom + 8, r: 2,
        fill: "var(--cqm-solo)", "aria-hidden": "true"}));
    }
  }
  host.replaceChildren(chart);
  bindTrendInteraction(chart, host, layout, data, lines, cumulative, limit);
  for (const series of lines.filter((entry) => entry[trendMode].some((value) => value !== null))) {
    legend.append(label(series.name, series.color));
  }
  if (data.some(({official}) => official !== null)) {
    const reference = label("官方周额度", "transparent");
    reference.setAttribute("data-trend-reference", "");
    legend.append(reference);
  }
  if (!cumulative && data.some(({solo}) => solo)) legend.append(label("单成员活跃时段", "var(--cqm-solo)"));
  detail.textContent = "悬停或轻点可查看采样点。键盘可使用左右方向键切换时段。";
}

const payload = JSON.parse(get("cqm-data").textContent);
let current = payload.summary;
let requestId = 0;
let shownWeek = "";
let limitOverride = null;
let currentMemberPlans = [];
let trendMode = "cumulative";
let trendSelectedTime = null;
let timelineWidth = 0;

const trendButtons = Array.from(document.querySelectorAll("[data-trend-mode]"));
for (const button of trendButtons) {
  button.addEventListener("click", () => {
    trendMode = button.dataset.trendMode;
    for (const option of trendButtons) option.setAttribute("aria-pressed", String(option === button));
    renderTimeline(current);
  });
}
const trendResize = new ResizeObserver(() => {
  if (get("timeline").clientWidth !== timelineWidth) renderTimeline(current);
});
trendResize.observe(get("timeline"));


function updateCountdown() {
  if (!current) return;
  if (shownWeek) { get("weekly-reset").textContent = "该统计周已归档"; return; }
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

function memberSyncState(member, summary) {
  const sampled = number(summary.generated_at_epoch);
  const seen = number(member.last_seen_epoch);
  const age = number(member.stale_hours_ago) ?? (sampled !== null && seen !== null ? Math.max(0, sampled - seen) / 3600 : null);
  return {age, stale: Boolean((member.is_stale ?? member.stale) || age > 24)};
}

function memberHeartbeat(member, summary) {
  const {age, stale} = memberSyncState(member, summary);
  const name = stale ? (age === null ? "未同步" : "未同步 " + age.toFixed(1) + "h")
    : member.window_aligned === false ? "跨周"
    : age === null ? "在线" : age < 1 / 6 ? "刚刚同步" : "已同步";
  const heartbeat = element("span", name, stale ? "cqm-heartbeat is-stale" : "cqm-heartbeat");
  const lastSeen = dateText(stamp(member.last_seen_epoch, member.last_seen_iso));
  if (lastSeen !== "—") heartbeat.title = "最近采集 " + lastSeen;
  return heartbeat;
}

function dashboardTrack(plan, maxUsed) {
  const track = memberTrack(plan, maxUsed);
  const scale = element("div", null, "cqm-track-scale");
  scale.setAttribute("aria-hidden", "true");
  const max = Math.max(35, plan.limit * 1.4, maxUsed + 4);
  for (const point of [0, plan.limit, max]) scale.append(element("span", limitText(point)));
  track.append(scale);
  return track;
}

function dashboardMemberRow(plan, maxUsed, summary) {
  const {member, used, limit, remaining, daily, projected, state, pace, share} = plan;
  const row = element("article", null, "cqm-member cqm-number");
  row.dataset.memberStatus = state;
  row.style.setProperty("--cqm-row-hue", used === null ? "var(--cqm-muted)" : getMemberHeat(used, limit).hue);

  const name = memberName(member);
  const avatar = element("span", name.match(/[\\p{L}\\p{N}]/u)?.[0]?.toUpperCase() || "·", "cqm-avatar");
  avatar.setAttribute("aria-hidden", "true");
  const head = element("header", null, "cqm-member-head");
  const meta = element("div", null, "cqm-member-meta");
  meta.append(element("h3", name));
  if (member.os) {
    const platform = element("span", member.os === "Darwin" ? "macOS" : member.os, "cqm-badge cqm-muted cqm-os");
    if (member.arch) platform.title = member.arch;
    meta.append(platform);
  }
  meta.append(memberBadge(plan));
  head.append(avatar, meta);

  const metric = element("div", null, "cqm-member-metric");
  const figures = element("span");
  figures.append(element("strong", percent(used), "cqm-member-number"),
    element("span", "/ " + limitText(limit) + " 红线", "cqm-member-context"));
  const remainingText = used === null ? "待同步" : state === "exceeded" ? plan.badge : "剩 " + percent(remaining);
  metric.append(figures, element("span", remainingText, "cqm-member-remaining"));

  const footer = element("div", null, "cqm-member-footer");
  if (daily !== null && state !== "exceeded") {
    footer.append(element("span", "日均可用 " + daily.toFixed(2) + "%/天"));
  }
  if (pace && projected !== null && state !== "approaching") {
    const forecast = element("span", "按当前节奏预计达 " + percent(projected));
    forecast.setAttribute("data-pace", "");
    footer.append(forecast);
  }
  footer.append(element("span", "等价成本 " + money(member.weighted_cost_usd)),
    element("span", "占已用池 " + percent(share)), element("span", int(member.sessions_counted) + " 个会话"),
    memberHeartbeat(member, summary));
  row.append(head, metric, dashboardTrack(plan, maxUsed), footer);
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
  plans.sort((a, b) => (b.used ?? -1) - (a.used ?? -1));
  currentMemberPlans = plans;
  const maxUsed = plans.reduce((max, plan) => Math.max(max, plan.used ?? 0), 0);
  get("member-rows").replaceChildren(...plans.map((plan) => dashboardMemberRow(plan, maxUsed, summary)));
  get("no-devices").hidden = plans.length > 0;
  get("single-member-hint").hidden = plans.length !== 1;

  const counts = {exceeded: 0, approaching: 0, pace: 0, ok: 0, unknown: 0};
  for (const plan of plans) counts[plan.state]++;
  const health = get("member-health");
  health.dataset.memberStatus = ["exceeded", "approaching", "pace", "ok"].find((state) => counts[state] > 0) || "unknown";
  const safe = counts.ok > 0 && counts.ok === plans.length;
  const hasWarnings = counts.exceeded + counts.approaching > 0;
  health.textContent = safe ? "全员安全" : hasWarnings ? counts.exceeded + " 超限 · " + counts.approaching + " 逼近"
    : counts.pace ? counts.pace + " 节奏预警" : "等待成员用量";
  const active = plans.filter(({member}) => member.window_aligned !== false && !memberSyncState(member, summary).stale).length;
  const activity = active === plans.length ? "共 " + active + " 位活跃成员" : active + " / " + plans.length + " 位成员在线";
  get("member-health-note").textContent = activity
    + (hasWarnings && counts.pace ? " · " + counts.pace + " 节奏预警" : "");
  get("member-limit-kpi").textContent = limitText(shownLimit);
  get("member-heading").textContent = "各成员周额度消耗监控（" + limitText(shownLimit) + " 警告红线）";
  get("member-limit-note").hidden = limitOverride === null;
  get("week-progress").textContent = "本周进度 " + percent(progress);
  renderAlerts(adjustedAlerts(summary, plans), safe, shownLimit);
}

function groupBroadcast() {
  const account = current.account || {};
  const limit = limitOverride ?? defaultMemberLimit(account);
  const residual = number(account.residual_quota_points);
  const lines = [
    shownWeek ? "Codex 历史周 " + shownWeek + " 额度播报" : "Codex 账号周额度播报",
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
function applyLimit() {
  if (shownWeek || limitInput.value === "" || !limitInput.validity.valid) return;
  limitOverride = limitInput.valueAsNumber;
  get("broadcast-status").textContent = "";
  get("broadcast-fallback").hidden = true;
  renderMembers(current);
  renderTimeline(current);
}
limitInput.addEventListener("input", applyLimit);
function stepLimit(change) {
  const value = limitInput.validity.valid && limitInput.value !== ""
    ? limitInput.valueAsNumber : limitOverride ?? defaultMemberLimit(current.account);
  limitInput.value = String(Math.max(Number(limitInput.min), Math.min(Number(limitInput.max), value + change)));
  applyLimit();
}
get("decrease-limit").addEventListener("click", () => stepLimit(-1));
get("increase-limit").addEventListener("click", () => stepLimit(1));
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
  get("source").dataset.live = String(source === "实时同步");
  const generated = dateText(stamp(summary.generated_at_epoch, summary.generated_at));
  get("timestamp").textContent = generated === "—" ? "采集时间未知" : "更新于 " + generated;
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
  renderTimeline(summary);
  renderActivity(summary);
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

const summaryEndpoint = payload.api_url ? new URL(payload.api_url, document.baseURI) : null;
const historyWeek = get("history-week-select");
const memberAdmin = get("member-admin-modal");
const adminForm = get("member-admin-form");
const adminFields = get("member-admin-fields");
const adminDefault = get("member-admin-default-limit");
const adminRows = get("member-admin-rows");
const adminSave = get("member-admin-save");
const adminStatus = get("member-admin-status");
let historyRequest = 0;
let adminLoad = 0;
let adminBusy = false;
let adminEditable = false;
let adminRules = Object.create(null);
const adminDevices = new Map();
let armedDelete = null;

function apiEndpoint(path) {
  return new URL(path, summaryEndpoint);
}

async function apiJSON(url, options = {}) {
  const response = await fetch(url, {...options, cache: "no-store", credentials: "same-origin"});
  if (response.status === 401) {
    get("auth-notice").hidden = false;
    throw new Error("登录已失效，请重新加载页面并登录后再试");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.error === "string" ? " · " + body.error : "";
    throw new Error("HTTP " + response.status + detail);
  }
  return response.json();
}

async function loadHistory() {
  const id = ++historyRequest;
  try {
    const result = await apiJSON(apiEndpoint("history"));
    if (id !== historyRequest || !Array.isArray(result.weeks)) return;
    const selected = historyWeek.value;
    const weeks = new Set(result.weeks.filter((week) => typeof week === "string" && /^\\d{4}-\\d{2}-\\d{2}$/.test(week)));
    if (selected) weeks.add(selected);
    const options = [new Option("本周（实时）", "")];
    for (const week of [...weeks].sort().reverse()) options.push(new Option("历史周 " + week, week));
    historyWeek.replaceChildren(...options);
    historyWeek.value = selected;
  } catch {
    // Older servers can still serve the current summary without history support.
  }
}

function showWeek(week) {
  if (shownWeek !== week) {
    limitOverride = null;
    trendSelectedTime = null;
  }
  shownWeek = week;
  const archived = Boolean(week);
  historyWeek.value = week;
  get("history-banner").hidden = !archived;
  get("history-label").textContent = archived ? "历史周归档 · " + week + "（只读）" : "";
  get("open-member-admin").disabled = archived;
  for (const control of [limitInput, get("increase-limit"), get("decrease-limit")]) control.disabled = archived;
}

async function refresh(week = historyWeek.value, updateWeeks = false) {
  const id = ++requestId;
  get("refresh").disabled = true;
  get("open-member-admin").disabled = true;
  setMessage(week ? "正在加载历史周…" : "正在刷新 API 数据…");
  if (updateWeeks) loadHistory();
  try {
    const endpoint = week ? apiEndpoint("history") : summaryEndpoint;
    if (week) endpoint.searchParams.set("week", week);
    const summary = validated(await apiJSON(endpoint));
    if (id !== requestId) return;
    showWeek(week);
    render(summary, week ? "历史周归档" : "实时同步");
    setMessage(week ? "" : "API 数据已刷新");
  } catch (error) {
    if (id !== requestId) return;
    historyWeek.value = shownWeek;
    setMessage((week ? "历史周加载失败 · " : "刷新失败 · ") + error.message);
  } finally {
    if (id === requestId) {
      get("refresh").disabled = false;
      get("open-member-admin").disabled = Boolean(shownWeek);
    }
  }
}

function setAdminStatus(message, tone = "") {
  adminStatus.textContent = message;
  adminStatus.dataset.tone = tone;
}

function setAdminBusy(busy) {
  adminBusy = busy;
  adminFields.disabled = busy || !adminEditable;
  adminSave.disabled = busy || !adminEditable;
  for (const button of memberAdmin.querySelectorAll("[data-admin-close]")) button.disabled = busy;
}

function resetArmedDelete() {
  if (armedDelete) {
    armedDelete.textContent = "删除设备";
    delete armedDelete.dataset.armed;
    armedDelete = null;
  }
}

function adminField(name, options) {
  const field = element("label", name);
  const input = element("input", null, "cqm-admin-input");
  Object.assign(input, options);
  field.append(input);
  return {field, input};
}

function addAdminDevice(device) {
  if (typeof device.id !== "string" || !device.id || device.id === "." || device.id === "..") return;
  const id = device.id;
  const rule = adminRules[id] || {};
  const row = element("article", null, "cqm-admin-row");
  row.dataset.deviceId = id;
  const identity = element("header", null, "cqm-admin-device");
  identity.append(element("strong", device.display_name || device.raw_display_name || id),
    element("span", id, "cqm-code"));
  if (device.os) identity.append(element("span", device.os === "Darwin" ? "macOS" : device.os, "cqm-badge"));
  const weekly = number(device.quota_points_used);
  if (weekly !== null) identity.append(element("span", percent(weekly), "cqm-number"));
  if (device.last_seen_iso) {
    identity.append(element("span", dateText(stamp(null, device.last_seen_iso)), "cqm-muted"));
  }
  const remove = element("button", "删除设备", "cqm-action cqm-admin-delete");
  remove.type = "button";
  remove.addEventListener("click", () => deleteAdminDevice(id, remove));
  identity.append(remove);

  const name = adminField("中文显示名", {type: "text", placeholder: device.raw_display_name || id,
    value: device.configured_display_name ?? rule.display_name ?? ""});
  const limit = adminField("专属红线 %", {type: "number", min: "0.01", max: "100", step: "any",
    placeholder: "跟随默认", value: device.configured_limit_percent ?? rule.limit_percent ?? ""});
  const group = adminField("合并归属", {type: "text", placeholder: "可选：填同一成员名合并",
    value: device.configured_group_as ?? rule.group_as ?? ""});
  const edit = element("div", null, "cqm-admin-edit");
  edit.append(name.field, limit.field, group.field);
  row.append(identity, edit);
  adminRows.append(row);
  adminDevices.set(id, {row, name: name.input, limit: limit.input, group: group.input});
}

async function openMemberAdmin() {
  if (get("open-member-admin").disabled || memberAdmin.open) return;
  const pending = ++adminLoad;
  adminEditable = false;
  adminRules = Object.create(null);
  adminDevices.clear();
  adminRows.replaceChildren();
  adminDefault.value = "";
  setAdminBusy(false);
  setAdminStatus("正在加载成员配置…");
  memberAdmin.hidden = false;
  memberAdmin.showModal();
  try {
    const result = await apiJSON(apiEndpoint("members-config"));
    if (pending !== adminLoad || !memberAdmin.open) return;
    const config = result.config || {};
    adminEditable = result.editable === true;
    adminRules = Object.assign(Object.create(null), config.members);
    adminDefault.value = String(number(config.default_limit_percent) ?? defaultMemberLimit(current.account));
    for (const device of records(result.devices)) addAdminDevice(device);
    if (!adminDevices.size) adminRows.append(element("p", "暂无已同步设备。", "cqm-empty"));
    setAdminStatus(adminEditable ? "" : "当前服务的成员配置为只读。");
  } catch (error) {
    if (pending === adminLoad && memberAdmin.open) setAdminStatus("加载失败 · " + error.message, "error");
  } finally {
    if (pending === adminLoad && memberAdmin.open) setAdminBusy(false);
  }
}

function closeMemberAdmin() {
  if (adminBusy || !memberAdmin.open) return;
  adminLoad++;
  resetArmedDelete();
  memberAdmin.close();
  memberAdmin.hidden = true;
}
memberAdmin.addEventListener("cancel", (event) => {
  event.preventDefault();
  closeMemberAdmin();
});
memberAdmin.addEventListener("click", (event) => {
  if (event.target === memberAdmin) closeMemberAdmin();
});
for (const button of memberAdmin.querySelectorAll("[data-admin-close]")) button.addEventListener("click", closeMemberAdmin);

function applyMemberUpdate(summary) {
  requestId++;
  limitOverride = null;
  showWeek("");
  get("refresh").disabled = false;
  render(summary, "实时同步");
}

adminForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!adminEditable || adminBusy || !adminForm.reportValidity()) return;
  resetArmedDelete();
  const members = Object.assign(Object.create(null), adminRules);
  for (const [id, fields] of adminDevices) {
    const rule = {};
    if (fields.name.value.trim()) rule.display_name = fields.name.value.trim();
    if (fields.limit.value !== "") rule.limit_percent = fields.limit.valueAsNumber;
    if (fields.group.value.trim()) rule.group_as = fields.group.value.trim();
    if (Object.keys(rule).length) members[id] = rule;
    else delete members[id];
  }
  const defaultLimit = adminDefault.valueAsNumber;
  setAdminBusy(true);
  setAdminStatus("正在保存成员配置…");
  try {
    const update = await apiJSON(apiEndpoint("members-config"), {
      method: "PUT", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({default_limit_percent: defaultLimit, members}),
    });
    const summary = validated(update.summary);
    adminRules = Object.assign(Object.create(null), update.config?.members ?? members);
    applyMemberUpdate(summary);
    setMessage("成员配置已保存并生效");
    setAdminStatus("已保存并生效", "success");
  } catch (error) {
    setAdminStatus("保存失败 · " + error.message, "error");
  } finally {
    setAdminBusy(false);
  }
});

async function deleteAdminDevice(id, button) {
  if (!adminEditable || adminBusy) return;
  if (armedDelete !== button) {
    resetArmedDelete();
    armedDelete = button;
    button.dataset.armed = "true";
    button.textContent = "确认删除？";
    setAdminStatus("再次点击将删除该设备、本周历史记录及其专属配置。");
    return;
  }
  resetArmedDelete();
  setAdminBusy(true);
  setAdminStatus("正在删除设备…");
  try {
    const endpoint = apiEndpoint("devices/" + encodeURIComponent(id));
    endpoint.search = "include_current_history=1&prune_config=1";
    const result = await apiJSON(endpoint, {method: "DELETE"});
    const summary = validated(result.summary);
    adminDevices.get(id).row.remove();
    adminDevices.delete(id);
    delete adminRules[id];
    if (!adminDevices.size) adminRows.append(element("p", "暂无已同步设备。", "cqm-empty"));
    applyMemberUpdate(summary);
    setMessage("设备已删除");
    setAdminStatus("设备已删除", "success");
  } catch (error) {
    setAdminStatus("删除失败 · " + error.message, "error");
  } finally {
    setAdminBusy(false);
  }
}

get("import-json").addEventListener("click", () => get("file").click());
get("file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  const id = ++requestId;
  get("refresh").disabled = false;
  try {
    const summary = validated(JSON.parse((await file.text()).replace(/^\\uFEFF/, "")));
    if (id !== requestId) return;
    showWeek("");
    render(summary, summary.is_demo ? "示例数据" : "本地文件");
    setMessage("已打开 " + file.name);
  } catch (error) {
    if (id === requestId) {
      get("open-member-admin").disabled = Boolean(shownWeek);
      setMessage("无法读取 summary.json · " + error.message);
    }
  }
});

const dashboardPage = get("dashboard-page");
const systemTheme = matchMedia("(prefers-color-scheme: dark)");
const themeToggle = get("theme-toggle");

function syncThemeControl() {
  const theme = dashboardPage.dataset.cqmTheme ?? (systemTheme.matches ? "dark" : "light");
  dashboardPage.dataset.themeCurrent = theme;
  const label = theme === "dark" ? "切换浅色主题" : "切换深色主题";
  themeToggle.setAttribute("aria-label", label);
  themeToggle.title = label;
}

themeToggle.addEventListener("click", () => {
  dashboardPage.dataset.cqmTheme = dashboardPage.dataset.themeCurrent === "dark" ? "light" : "dark";
  syncThemeControl();
});
systemTheme.addEventListener("change", syncThemeControl);
syncThemeControl();
initActivityTooltip();

render(current, current.is_demo ? "示例数据" : "汇总快照");
if (payload.api_url) {
  get("refresh").hidden = false;
  historyWeek.hidden = false;
  get("open-member-admin").hidden = false;
  get("refresh").addEventListener("click", () => refresh(historyWeek.value, true));
  historyWeek.addEventListener("change", () => refresh(historyWeek.value));
  get("return-live-week").addEventListener("click", () => {
    historyWeek.value = "";
    refresh("");
  });
  get("open-member-admin").addEventListener("click", openMemberAdmin);
  if (payload.auto_refresh) refresh("", true);
  else loadHistory();
}
setInterval(updateCountdown, 1000 * 10);

})();
</script>
</body>
</html>
`;
// END GENERATED DASHBOARD

const LOGIN_HTML = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Codex 成员周额度监控 · 团队口令验证</title>
  <style>
    :root {
      color-scheme: light;
      font: 100%/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      --canvas: #f8fafc;
      --ambient: #e6ebff;
      --card: #fff;
      --ink: #101828;
      --muted: #526178;
      --hairline: #dfe5ef;
      --field: #f8fafc;
      --field-border: #cbd5e1;
      --placeholder: #5e6c82;
      --focus: #315de6;
      --focus-halo: rgb(49 93 230 / 15%);
      --button: linear-gradient(112deg, #2455db, #4f46d9);
      --button-shadow: 0 4px 10px rgb(48 70 204 / 23%);
      --card-shadow: 0 2px 6px rgb(15 23 42 / 4%), 0 20px 55px -18px rgb(40 55 104 / 24%);
      --error-ink: #a32136;
      --error-fill: #fff1f3;
      --error-border: #f2b6c1;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        color-scheme: dark;
        --canvas: #090d16;
        --ambient: #1a2046;
        --card: #111726;
        --ink: #eef2ff;
        --muted: #a8b4ca;
        --hairline: #293349;
        --field: #0c1220;
        --field-border: #38445e;
        --placeholder: #98a6bf;
        --focus: #8ca4ff;
        --focus-halo: rgb(106 134 255 / 24%);
        --button: linear-gradient(112deg, #2f5add, #5546db);
        --button-shadow: 0 4px 14px rgb(49 70 212 / 33%);
        --card-shadow: 0 2px 8px rgb(0 0 0 / 25%), 0 24px 64px -18px rgb(0 0 0 / 60%);
        --error-ink: #ffb4c0;
        --error-fill: #321d2b;
        --error-border: #683448;
      }
    }
    body {
      box-sizing: border-box;
      display: grid;
      min-height: 100vh;
      min-height: 100svh;
      margin: 0;
      padding: 24px 16px;
      place-items: center;
      background: radial-gradient(ellipse 38rem 26rem at 50% 0%, var(--ambient), transparent 78%), var(--canvas);
      color: var(--ink);
    }
    main {
      box-sizing: border-box;
      width: 100%;
      max-width: 400px;
      padding: 36px 32px;
      border: 1px solid var(--hairline);
      border-radius: 20px;
      background: var(--card);
      box-shadow: var(--card-shadow);
    }
    header { margin-bottom: 26px; text-align: center; }
    .emblem { display: block; margin: 0 auto 18px; filter: drop-shadow(0 6px 10px rgb(57 77 221 / 25%)); }
    h1 {
      margin: 0;
      font-size: clamp(1.25rem, 5.4vw, 1.5625rem);
      font-weight: 700;
      line-height: 1.28;
      letter-spacing: -.025em;
    }
    .subtitle { margin: 8px 0 0; color: var(--muted); font-size: .875rem; }
    label { display: block; margin-bottom: 7px; font-size: .8125rem; font-weight: 650; }
    input, button {
      box-sizing: border-box;
      width: 100%;
      min-height: 48px;
      padding: 11px 13px;
      border-radius: 12px;
      font: inherit;
    }
    input {
      display: block;
      border: 1px solid var(--field-border);
      background: var(--field);
      color: var(--ink);
      transition: border-color 140ms ease, box-shadow 140ms ease;
    }
    input::placeholder { color: var(--placeholder); opacity: 1; }
    input[aria-invalid="true"] { border-color: var(--error-border); }
    input:focus {
      border-color: var(--focus);
      outline: 1px solid var(--focus);
      outline-offset: -1px;
      box-shadow: 0 0 0 4px var(--focus-halo);
    }
    button {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      margin-top: 12px;
      border: 1px solid transparent;
      background: var(--button);
      box-shadow: var(--button-shadow);
      color: #fff;
      font-size: .9375rem;
      font-weight: 650;
      cursor: pointer;
      transition: transform 160ms ease-out, filter 160ms ease-out;
    }
    @media (hover: hover) {
      button:enabled:hover { transform: translateY(-1px); filter: brightness(1.06); }
    }
    button:enabled:active { transform: translateY(1px); filter: brightness(.96); }
    button:focus-visible { outline: 2px solid var(--focus); outline-offset: 3px; }
    button:disabled { opacity: .8; box-shadow: none; cursor: wait; }
    button:disabled::before {
      box-sizing: border-box;
      width: 13px;
      height: 13px;
      border: 2px solid rgb(255 255 255 / 45%);
      border-top-color: #fff;
      border-radius: 50%;
      content: "";
      animation: login-spin .8s linear infinite;
    }
    @keyframes login-spin { to { transform: rotate(1turn); } }
    .error {
      margin: 9px 0 0;
      padding: 9px 11px;
      border: 1px solid var(--error-border);
      border-radius: 9px;
      background: var(--error-fill);
      color: var(--error-ink);
      font-size: .8125rem;
    }
    footer {
      margin-top: 24px;
      padding-top: 16px;
      border-top: 1px solid var(--hairline);
      color: var(--muted);
      font-size: .75rem;
      text-align: center;
    }
    .sr-only {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      white-space: nowrap;
      clip-path: inset(50%);
    }
    @media (max-width: 360px) {
      main { padding-inline: 24px; }
    }
    @media (prefers-reduced-motion: reduce) {
      input, button { transition: none; }
      button:enabled:hover, button:enabled:active { transform: none; }
      button:disabled::before { animation: none; }
    }
  </style>
</head>
<body>
  <main aria-labelledby="login-title">
    <header>
      <svg class="emblem" width="48" height="48" viewBox="0 0 48 48" aria-hidden="true" focusable="false">
        <defs>
          <linearGradient id="emblem-fill" x1="0" y1="0" x2="1" y2="1">
            <stop stop-color="#3973fa"/>
            <stop offset="1" stop-color="#5341dc"/>
          </linearGradient>
        </defs>
        <path fill="url(#emblem-fill)" d="M24 0C43.8 0 48 4.2 48 24S43.8 48 24 48 0 43.8 0 24 4.2 0 24 0Z"/>
        <path d="M14.5 30v3.5M21 26v7.5M27.5 21.5v12M34 15.5v18" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round"/>
        <path d="M14.5 19h7" stroke="#c7d2fe" stroke-width="2" stroke-linecap="round"/>
      </svg>
      <h1 id="login-title">Codex 成员周额度监控</h1>
      <p class="subtitle">输入团队口令查看全员 25% 红线实时看板</p>
    </header>
    <form id="login-form" method="post" action="/api/login">
      <label for="token">团队口令</label>
      <input id="token" name="token" type="password" autocomplete="current-password" placeholder="请输入团队口令" required>
      <!-- LOGIN_ERROR -->
      <button type="submit">进入实时看板</button>
    </form>
    <span id="login-status" class="sr-only" role="status"></span>
    <footer>仅统计数值与额度水位 · 零对话正文存储</footer>
  </main>
  <script>
    (() => {
      const form = document.getElementById("login-form");
      const password = document.getElementById("token");
      const button = form.querySelector("button");
      const status = document.getElementById("login-status");
      const initialLabel = button.textContent;
      const error = form.querySelector(".error");
      if (error) {
        error.id = "login-error";
        password.setAttribute("aria-invalid", "true");
        password.setAttribute("aria-describedby", error.id);
      }
      form.addEventListener("submit", event => {
        if (button.disabled) {
          event.preventDefault();
          return;
        }
        button.disabled = true;
        button.textContent = "正在验证…";
        status.textContent = "正在验证团队口令";
      });
      window.addEventListener("pageshow", () => {
        button.disabled = false;
        button.textContent = initialLabel;
        status.textContent = "";
      });
    })();
  </script>
</body>
</html>`;

const LOGOUT_FORM = `<form action="/api/logout" method="post" style="text-align:center;margin:1rem">
  <input type="hidden" name="redirect" value="1">
  <button type="submit" style="background:none;border:0;color:inherit;opacity:.75;text-decoration:underline;cursor:pointer">退出登录</button>
</form>`;

// Aggregation mirrors codex_quota/aggregator.py.
function number(value, fallback = null) {
  return Number.isFinite(value) ? value : fallback;
}

function usage(record, key) {
  return Math.max(0, number(record[key], 0));
}

function isObject(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function object(value) {
  return isObject(value) ? value : {};
}

function records(value) {
  return Array.isArray(value) ? value.filter(isObject) : [];
}

function validSnapshot(value) {
  const deviceId = object(value?.device).id;
  return isObject(value) && typeof deviceId === "string" && Boolean(deviceId.trim()) && isObject(value.totals);
}

function iso(epoch) {
  if (epoch === null) return null;
  let seconds = Math.floor(epoch);
  let micros = round((epoch - seconds) * 1e6, 0);
  if (micros === 1e6) {
    seconds += 1;
    micros = 0;
  }
  const date = new Date(seconds * 1000);
  if (!(date.getUTCFullYear() >= 1 && date.getUTCFullYear() <= 9999)) return null;
  const base = date.toISOString().slice(0, 19);
  return micros ? `${base}.${String(micros).padStart(6, "0")}Z` : `${base}Z`;
}

function fixed(value, digits) {
  const text = value.toFixed(digits);
  // A dyadic number is exactly halfway at this precision only if this is an odd integer.
  const twice = Math.abs(value) * 2 ** (digits + 1);
  if (Number.isSafeInteger(twice) && twice % 2 === 1 && Number(text.at(-1)) % 2 === 1) {
    return (Number(text) - Math.sign(value) / 10 ** digits).toFixed(digits);
  }
  return text;
}

function round(value, digits) {
  return Number(fixed(value, digits));
}

function sum(items, select) {
  let total = 0;
  let correction = 0;
  for (const item of items) {
    const value = select(item);
    const next = total + value;
    correction += Math.abs(total) >= Math.abs(value) ? (total - next) + value : (value - next) + total;
    total = next;
  }
  return Number.isFinite(correction) && correction !== 0 ? total + correction : total;
}

function compareText(left, right) {
  if (left === right) return 0;
  const rightChars = right[Symbol.iterator]();
  for (const char of left) {
    const other = rightChars.next();
    if (other.done) return 1;
    if (char !== other.value) return char.codePointAt(0) - other.value.codePointAt(0);
  }
  return -1;
}

function usageFields(record) {
  return Object.fromEntries(USAGE_FIELDS.map(key => [key, usage(record, key)]));
}

function latestPerDevice(snapshots) {
  const devices = new Map();
  for (const snapshot of snapshots) {
    if (!validSnapshot(snapshot)) continue;
    const id = snapshot.device.id;
    const previous = devices.get(id);
    if (!previous || number(snapshot.generated_at_epoch, 0) >= number(previous.generated_at_epoch, 0)) {
      devices.set(id, snapshot);
    }
  }
  return [...devices.values()];
}

function officialReset(window) {
  return window.source === "rate_limits.secondary" || window.source === "rate_limit_secondary";
}

function activeWindow(snapshots, now) {
  let target = snapshots.length ? object(snapshots[0].window) : {};
  for (const snapshot of snapshots) {
    const window = object(snapshot.window);
    const reset = number(window.resets_at);
    const targetReset = number(target.resets_at);
    if (reset !== null) {
      if (targetReset === null || reset > targetReset
          || (reset === targetReset && officialReset(window) && !officialReset(target))) target = window;
    } else if (targetReset === null && number(window.end_epoch, -Infinity) > number(target.end_epoch, -Infinity)) {
      target = window;
    }
  }
  const resetsAt = number(target.resets_at);
  const start = number(target.start_epoch);
  const end = number(target.end_epoch, resetsAt);
  let elapsed = 0;
  let remaining = 0;
  let progress = 0;
  if (start !== null && end !== null) {
    const duration = Math.max(0, end - start);
    const elapsedSeconds = Math.min(duration, Math.max(0, now - start));
    elapsed = elapsedSeconds / DAY_SECONDS;
    remaining = Math.max(0, (end - now) / DAY_SECONDS);
    progress = elapsedSeconds / Math.max(1, duration) * 100;
  }
  const window = {
    start_epoch: start,
    end_epoch: end,
    resets_at: resetsAt,
    resets_at_iso: target.resets_at_iso || iso(resetsAt),
    seconds_remaining: resetsAt === null ? 0 : Math.max(0, Math.trunc(resetsAt - now)),
    window_minutes: number(target.window_minutes, WEEK_MINUTES),
    elapsed_days: round(elapsed, 2),
    remaining_days: round(remaining, 2),
    progress_percent: round(progress, 2),
  };
  return { window, elapsed, remaining };
}

function matchesWindow(snapshot, target) {
  const window = object(snapshot.window);
  const key = target.resets_at === null ? "end_epoch" : "resets_at";
  const epoch = number(window[key]);
  return epoch !== null && target[key] !== null && Math.abs(epoch - target[key]) <= WINDOW_TOLERANCE;
}

function latestLimit(snapshots, kind) {
  let latest = null;
  let latestEpoch = -Infinity;
  let latestUsed = -Infinity;
  for (const snapshot of snapshots) {
    const limit = object(object(snapshot.rate_limits)[kind]);
    const epoch = number(limit.observed_at_epoch, 0);
    const used = number(limit.used_percent);
    if (used !== null && (epoch > latestEpoch || (epoch === latestEpoch && used > latestUsed))) {
      latest = limit;
      latestEpoch = epoch;
      latestUsed = used;
    }
  }
  return latest ? [Math.max(0, latestUsed), number(latest.resets_at)] : [0, null];
}

function costSpans(snapshot) {
  const window = object(snapshot.window);
  const reset = number(window.resets_at);
  const start = number(window.start_epoch, -Infinity);
  const end = number(window.end_epoch, Infinity);
  const samples = new Map();
  for (const sample of records(snapshot.rate_limit_samples)) {
    const epoch = number(sample.ts_epoch);
    const cost = number(sample.cum_weighted_cost_usd);
    const sampleReset = number(sample.resets_at, reset);
    if (epoch === null || cost === null || epoch < start || epoch > end) continue;
    if (reset === null || Math.abs(sampleReset - reset) <= WINDOW_TOLERANCE) {
      samples.set(epoch, [epoch, cost, number(sample.secondary_used_percent)]);
    }
  }
  const ordered = [...samples.values()].sort((left, right) => left[0] - right[0]);
  const intervals = [];
  const candidates = [];
  for (let index = 1; index < ordered.length; index += 1) {
    const [left, previousCost, previousUsed] = ordered[index - 1];
    const [right, cost, used] = ordered[index];
    const deltaCost = cost - previousCost;
    if (deltaCost <= 0) continue;
    intervals.push([left, right]);
    if (used !== null && previousUsed !== null && used - previousUsed >= 1) {
      candidates.push([left, right, deltaCost, used - previousUsed]);
    }
  }
  if (ordered.length < 2) {
    for (const bucket of records(snapshot.hourly_buckets)) {
      const epoch = number(bucket.bucket_epoch);
      if (epoch !== null && usage(bucket, "weighted_cost_usd") > 0) intervals.push([epoch, epoch + 3600]);
    }
  }
  return { intervals, candidates };
}

function calibrate(snapshots, override) {
  if (override > 0) {
    return {
      status: "manual", usd_per_percent: override, confidence: "manual", solo_intervals_used: 0,
      solo_delta_percent_total: 0, solo_delta_cost_usd_total: 0, manual_override: true,
      note: "使用手动指定的每百分点权重成本。",
    };
  }
  const spans = snapshots.map(costSpans);
  let pairs = [];
  for (const [index, { candidates }] of spans.entries()) {
    for (const [start, end, cost, used] of candidates) {
      const overlap = spans.some(({ intervals }, peer) => peer !== index && intervals.some(
        ([left, right]) => left <= end + ACTIVITY_PADDING && right >= start - ACTIVITY_PADDING,
      ));
      if (!overlap) pairs.push([cost, used]);
    }
  }
  if (pairs.length >= 3) {
    const ratios = pairs.map(([cost, used]) => cost / used).sort((left, right) => left - right);
    const midpoint = Math.floor(ratios.length / 2);
    const median = ratios.length % 2 ? ratios[midpoint] : (ratios[midpoint - 1] + ratios[midpoint]) / 2;
    pairs = pairs.filter(([cost, used]) => median * 0.25 <= cost / used && cost / used <= median * 4);
  }
  const totalCost = sum(pairs, ([cost]) => cost);
  const totalUsed = sum(pairs, ([, used]) => used);
  let confidence = "uncalibrated";
  if (totalUsed >= 10 && pairs.length >= 3) confidence = "high";
  else if (totalUsed >= 3) confidence = "medium";
  else if (totalUsed >= 1) confidence = "low";
  return {
    status: pairs.length ? "calibrated" : "uncalibrated",
    usd_per_percent: pairs.length ? totalCost / totalUsed : null,
    confidence, solo_intervals_used: pairs.length,
    solo_delta_percent_total: totalUsed, solo_delta_cost_usd_total: totalCost, manual_override: false,
    note: pairs.length ? "根据单设备活跃区间估算。" : "单设备活跃样本不足，按权重成本分摊官方用量。",
  };
}

function deviceRows(snapshots, alignedIds, now, staleHours, totalCost, monitored, used, calibrated) {
  return snapshots.map(snapshot => {
    const { device, totals } = snapshot;
    const id = device.id;
    const aligned = alignedIds.has(id);
    const cost = usage(totals, "weighted_cost_usd");
    const fraction = aligned && totalCost > 0 ? cost / totalCost : 0;
    const points = monitored * fraction;
    const lastSeen = number(snapshot.generated_at_epoch);
    const name = typeof device.display_name === "string" && device.display_name ? device.display_name : id;
    const shareOfUsed = used <= 0 ? 0 : (calibrated ? points / used * 100 : fraction * 100);
    return {
      id, device_id: id, display_name: name,
      os: device.os ?? null, arch: device.arch ?? null, account_fingerprint: snapshot.account_fingerprint ?? null,
      last_seen_epoch: lastSeen, last_seen_iso: snapshot.generated_at || iso(lastSeen),
      window_resets_at: object(snapshot.window).resets_at ?? null, window_aligned: aligned,
      is_stale: lastSeen !== null && now - lastSeen > staleHours * 3600,
      sessions_counted: usage(totals, "sessions_counted"), events_deduped: usage(totals, "events_deduped"),
      weighted_cost_usd: cost, ...usageFields(totals),
      share_of_monitored_percent: fraction * 100, quota_points_used: points,
      share_of_used_percent: shareOfUsed,
    };
  });
}

function mergeMemberRows(rows, name) {
  const aligned = rows.filter(row => row.window_aligned);
  const active = aligned.length ? aligned : rows;
  const newest = active.reduce((best, row) => number(row.last_seen_epoch, -Infinity) > number(best.last_seen_epoch, -Infinity) ? row : best);
  const id = rows.reduce((best, row) => row.device_id < best ? row.device_id : best, rows[0].device_id);
  const merged = { ...newest, id, device_id: id, display_name: name };
  for (const key of MEMBER_TOTAL_FIELDS) merged[key] = sum(active, row => row[key]);
  for (const key of ["os", "arch", "account_fingerprint"]) {
    if (active.some(row => row[key] !== merged[key])) merged[key] = null;
  }
  return merged;
}

function memberMetrics(row, name, limit, elapsed, remaining, now) {
  const used = row.quota_points_used;
  const projected = elapsed >= 0.5 && row.window_aligned && used > 0 ? round(Math.min(100, used / (elapsed / 7)), 2) : null;
  let status = "ok";
  if (used >= limit) status = "exceeded";
  else if (used >= limit * 0.8) status = "approaching";
  const lastSeen = row.last_seen_epoch;
  return {
    ...row, member_name: name, member_limit_percent: limit,
    limit_utilization_percent: round(used / limit * 100, 2),
    quota_remaining_to_limit: round(limit - used, 2), limit_status: status,
    projected_quota_points: projected,
    will_exceed_at_current_pace: projected !== null && projected >= limit && status !== "exceeded",
    daily_budget_to_limit: remaining > 0 ? round(Math.max(0, limit - used) / Math.max(remaining, 1 / 24), 2) : 0,
    stale_hours_ago: lastSeen !== null ? round(Math.max(0, (now - lastSeen) / 3600), 1) : null,
  };
}

function memberRows(rows, rules, defaultLimit, elapsed, remaining, now) {
  const groups = new Map();
  for (const row of rows) {
    const rule = Object.hasOwn(rules, row.device_id) ? rules[row.device_id] : {};
    const name = rule.group_as;
    const key = name ? "group:" + name : "device:" + row.device_id;
    if (!groups.has(key)) groups.set(key, { name, rows: [], limits: [], rule });
    const group = groups.get(key);
    group.rows.push(row);
    if (Object.hasOwn(rule, "limit_percent")) group.limits.push(rule.limit_percent);
  }
  const members = [];
  const memberIds = new Map();
  for (const group of groups.values()) {
    const row = group.name ? mergeMemberRows(group.rows, group.name) : group.rows[0];
    const name = group.name ?? group.rule.display_name ?? row.display_name;
    const limit = group.limits.length ? group.limits.reduce((lowest, value) => Math.min(lowest, value)) : defaultLimit;
    for (const device of group.rows) memberIds.set(device.device_id, row.device_id);
    members.push(memberMetrics(row, name, limit, elapsed, remaining, now));
  }
  members.sort((left, right) => right.quota_points_used - left.quota_points_used
    || right.weighted_cost_usd - left.weighted_cost_usd || compareText(left.device_id, right.device_id));
  return { members, memberIds };
}

function modelRows(snapshots, totalCost, monitored) {
  const models = new Map();
  for (const snapshot of snapshots) {
    for (const [name, record] of Object.entries(object(snapshot.by_model))) {
      if (!isObject(record)) continue;
      const matchedRule = record.matched_rule ?? null;
      if (!models.has(name)) {
        models.set(name, { model: name, weighted_cost_usd: 0, is_fallback: false, matched_rule: matchedRule, ...usageFields({}) });
      }
      const row = models.get(name);
      row.is_fallback ||= record.is_fallback === true;
      if (row.matched_rule !== matchedRule) row.matched_rule = null;
      for (const key of USAGE_FIELDS) row[key] += usage(record, key);
      row.weighted_cost_usd += usage(record, "weighted_cost_usd");
    }
  }
  for (const row of models.values()) {
    const fraction = totalCost > 0 ? row.weighted_cost_usd / totalCost : 0;
    row.quota_points_used = monitored * fraction;
    row.share_of_cost_percent = 100 * fraction;
  }
  return [...models.values()].sort((left, right) => right.weighted_cost_usd - left.weighted_cost_usd || compareText(left.model, right.model));
}

function timeline(snapshots, memberIds) {
  const hours = new Map();
  const observations = new Map();
  for (const snapshot of snapshots) {
    const id = memberIds.get(snapshot.device.id);
    const generated = number(snapshot.generated_at_epoch, 0);
    for (const bucket of records(snapshot.hourly_buckets)) {
      const epoch = number(bucket.bucket_epoch);
      if (epoch === null) continue;
      if (!hours.has(epoch)) {
        hours.set(epoch, {
          bucket_epoch: epoch, bucket_iso: bucket.bucket_iso || iso(epoch), total_cost_usd: 0,
          by_device: Object.create(null), secondary_used_percent: null,
        });
      }
      const hour = hours.get(epoch);
      const cost = usage(bucket, "weighted_cost_usd");
      hour.total_cost_usd += cost;
      hour.by_device[id] = (hour.by_device[id] ?? 0) + cost;
      const endUsed = number(bucket.secondary_used_end);
      const used = endUsed ?? number(bucket.secondary_used_start);
      if (used === null) continue;
      const hasEnd = endUsed !== null;
      const previous = observations.get(epoch);
      if (!previous || hasEnd > previous.hasEnd || (hasEnd === previous.hasEnd
          && (generated > previous.generated || (generated === previous.generated && used > previous.used)))) {
        observations.set(epoch, { hasEnd, generated, used });
        hour.secondary_used_percent = used;
      }
    }
  }
  return [...hours.values()].sort((left, right) => left.bucket_epoch - right.bucket_epoch);
}

function alerts(weekly, primary, mixed, devices, warn, crit) {
  const entries = [];
  if (weekly >= crit) {
    entries.push({ level: "critical", code: "CRIT_WEEKLY_QUOTA", message: `周额度已使用 ${fixed(weekly, 1)}%。` });
  } else if (weekly >= warn) {
    entries.push({ level: "warning", code: "HIGH_WEEKLY_QUOTA", message: `周额度已使用 ${fixed(weekly, 1)}%。` });
  }
  if (primary >= 85) {
    entries.push({ level: "warning", code: "HIGH_PRIMARY_QUOTA", message: `短窗口额度已使用 ${fixed(primary, 1)}%。` });
  }
  if (mixed) entries.push({ level: "warning", code: "MIXED_ACCOUNTS", message: "快照包含多个帐号指纹，汇总可能混合不同帐号的用量。" });
  const stale = devices.filter(row => row.window_aligned && row.is_stale).map(row => row.display_name);
  if (stale.length) entries.push({ level: "info", code: "STALE_DEVICES", message: `设备快照较旧（${stale.join(", ")}）。` });
  return entries;
}

function limitLabel(limit) {
  const [mantissa, exponent] = limit.toExponential(5).split("e");
  const power = Number(exponent);
  if (power >= -4) return limit.toPrecision(6).replace(/0+$/, "").replace(/\.$/, "");
  return mantissa.replace(/0+$/, "").replace(/\.$/, "") + "e-" + String(-power).padStart(2, "0");
}

function* memberAlerts(members) {
  for (const member of members) {
    const name = member.member_name;
    const limit = limitLabel(member.member_limit_percent);
    const used = fixed(member.quota_points_used, 2);
    if (member.limit_status === "exceeded") {
      yield { level: "critical", code: "MEMBER_QUOTA_EXCEEDED", message: `成员 ${name} 已用周额度 ${used}%，达到 ${limit}% 红线。` };
    } else if (member.limit_status === "approaching") {
      yield { level: "warning", code: "MEMBER_QUOTA_NEAR_LIMIT", message: `成员 ${name} 已用周额度 ${used}%，接近 ${limit}% 红线。` };
    }
    if (member.will_exceed_at_current_pace) {
      const projected = fixed(member.projected_quota_points, 2);
      yield { level: "info", code: "MEMBER_PACE_WARNING", message: `成员 ${name} 按当前节奏预计本周达 ${projected}%，将触及 ${limit}% 红线。` };
    }
  }
}

function aggregateSnapshots(snapshots, options, now = Date.now() / 1000) {
  const latest = latestPerDevice(snapshots);
  const { window, elapsed, remaining } = activeWindow(latest, now);
  const aligned = latest.filter(snapshot => matchesWindow(snapshot, window));
  const alignedIds = new Set(aligned.map(snapshot => snapshot.device.id));
  const [secondary] = latestLimit(aligned, "secondary");
  const [primary, primaryReset] = latestLimit(aligned, "primary");
  const fingerprints = [...new Set(latest.map(snapshot => snapshot.account_fingerprint)
    .filter(value => typeof value === "string" && value))].sort(compareText);
  let newestPlan = null;
  for (const snapshot of aligned) {
    if (snapshot.plan_type && (!newestPlan || number(snapshot.generated_at_epoch, 0) > number(newestPlan.generated_at_epoch, 0))) {
      newestPlan = snapshot;
    }
  }
  const calibration = calibrate(aligned, options.usdPerPercent);
  const rate = calibration.usd_per_percent;
  const totalCost = sum(aligned, snapshot => usage(snapshot.totals, "weighted_cost_usd"));
  const monitored = rate === null ? (totalCost > 0 ? secondary : 0) : Math.min(secondary, totalCost / rate);
  const residual = rate === null ? null : Math.max(0, secondary - monitored);
  const residualShare = rate === null ? null : (secondary > 0 ? residual / secondary * 100 : 0);
  const devices = deviceRows(latest, alignedIds, now, options.staleHours, totalCost, monitored, secondary, rate !== null);
  const { members, memberIds } = memberRows(devices, options.members, options.defaultLimit, elapsed, remaining, now);
  const mixed = fingerprints.length > 1;
  return {
    schema_version: "1.0", generated_at: iso(now), generated_at_epoch: now, window,
    account: {
      plan_type: newestPlan?.plan_type ?? null, account_fingerprints: fingerprints, mixed_accounts_warning: mixed,
      primary_used_percent: primary, primary_resets_at: primaryReset,
      secondary_used_percent: secondary, secondary_remaining_percent: Math.max(0, 100 - secondary),
      total_monitored_cost_usd: totalCost,
      total_monitored_tokens: sum(aligned, snapshot => usage(snapshot.totals, "total_tokens")),
      total_monitored_events: sum(aligned, snapshot => usage(snapshot.totals, "events_counted")),
      monitored_quota_points: monitored, residual_quota_points: residual, residual_share_of_used_percent: residualShare,
      member_limit_percent: round(options.defaultLimit, 2),
      members_exceeded_count: members.filter(member => member.limit_status === "exceeded").length,
      members_approaching_count: members.filter(member => member.limit_status === "approaching").length,
      members_projected_exceed_count: members.filter(member => member.will_exceed_at_current_pace).length,
    },
    calibration,
    alerts: [...alerts(secondary, primary, mixed, devices, options.warn, options.crit), ...memberAlerts(members)],
    devices: members, models: modelRows(aligned, totalCost, monitored), timeline: timeline(aligned, memberIds),
  };
}

// HTTP and KV storage.
class RequestError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function responseHeaders(extra = {}) {
  return { "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", ...extra };
}

function json(payload, status = 200, extra) {
  return Response.json(payload, { status, headers: responseHeaders({ ...CORS_HEADERS, ...extra }) });
}

function html(body, status = 200) {
  return new Response(body, { status, headers: responseHeaders({ "Content-Type": "text/html; charset=utf-8" }) });
}

function unauthorized() {
  return json({ error: "unauthorized" }, 401, { "WWW-Authenticate": "Bearer" });
}

function redirectHome(cookie) {
  const headers = responseHeaders({ Location: "/" });
  if (cookie) headers["Set-Cookie"] = cookie;
  return new Response(null, { status: 302, headers });
}

function authCookie(url, value, maxAge) {
  const secure = url.protocol === "https:" ? "; Secure" : "";
  return `${COOKIE_NAME}=${encodeURIComponent(value)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${maxAge}${secure}`;
}

function cookieToken(request) {
  const cookie = request.headers.get("Cookie") ?? "";
  for (const pair of cookie.split(";")) {
    const item = pair.trimStart();
    if (!item.startsWith(COOKIE_NAME + "=")) continue;
    try {
      return decodeURIComponent(item.slice(COOKIE_NAME.length + 1));
    } catch {
      return null;
    }
  }
  return null;
}

function bearerToken(request) {
  const authorization = request.headers.get("Authorization");
  return authorization?.startsWith("Bearer ") ? authorization.slice(7) : null;
}

async function sha256(value) {
  return new Uint8Array(await crypto.subtle.digest("SHA-256", ENCODER.encode(value)));
}

async function matchesToken(candidate, token) {
  if (typeof candidate !== "string") return false;
  // The native Cloudflare comparison receives fixed-length digests for every candidate.
  const [left, right] = await Promise.all([sha256(JSON.stringify(candidate)), sha256(JSON.stringify(token))]);
  if (typeof crypto.subtle.timingSafeEqual === "function") return crypto.subtle.timingSafeEqual(left, right);
  // The standalone module also runs under Node's standard Web Crypto implementation.
  let difference = 0;
  for (let index = 0; index < left.length; index += 1) difference |= left[index] ^ right[index];
  return difference === 0;
}

async function readBody(request, limit, tooLarge) {
  if (Number(request.headers.get("Content-Length")) > limit) throw new RequestError(413, tooLarge);
  if (!request.body) return "";
  const reader = request.body.getReader();
  const parts = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > limit) {
        void reader.cancel().catch(() => {});
        throw new RequestError(413, tooLarge);
      }
      parts.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const part of parts) {
    bytes.set(part, offset);
    offset += part.byteLength;
  }
  return DECODER.decode(bytes);
}

function formPost(request) {
  return request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() === "application/x-www-form-urlencoded";
}

async function login(request, url, token) {
  const form = formPost(request);
  let candidate;
  try {
    const body = await readBody(request, 16 * 1024, "login body exceeds 16 KiB");
    candidate = form ? new URLSearchParams(body).get("token") : object(JSON.parse(body)).token;
  } catch (error) {
    if (error instanceof RequestError) throw error;
    throw new RequestError(400, "invalid login payload");
  }
  if (token && !await matchesToken(candidate, token)) {
    if (form) {
      return html(LOGIN_HTML.replace("<!-- LOGIN_ERROR -->", '<p class="error" role="alert">口令不正确，请重试。</p>'), 401);
    }
    return unauthorized();
  }
  const cookie = token ? authCookie(url, token, 2592000) : null;
  if (form) return redirectHome(cookie);
  return json({ ok: true }, 200, cookie ? { "Set-Cookie": cookie } : {});
}

async function dashboard(request, url, token) {
  if (!token) return html(DASHBOARD_HTML);
  if (await matchesToken(url.searchParams.get("token"), token)) {
    return redirectHome(authCookie(url, token, 2592000));
  }
  if (await matchesToken(cookieToken(request), token)) {
    return html(DASHBOARD_HTML.replace("</body>", LOGOUT_FORM + "\n</body>"));
  }
  return html(LOGIN_HTML);
}

async function sanitizeDeviceId(name) {
  const slug = name.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^[-_]+|[-_]+$/g, "") || "device";
  // The collector makes the slug. The CLI appends a hash of the original non-ASCII name.
  if (!/[^\x00-\x7F]/.test(name)) return slug;
  const digest = await sha256(name);
  const suffix = Array.from(digest.subarray(0, 6), byte => byte.toString(16).padStart(2, "0")).join("");
  return slug.slice(0, 80) + "-" + suffix;
}

function validWeek(date) {
  if (typeof date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(date) || date.startsWith("0000")) return false;
  const timestamp = Date.parse(date + "T00:00:00Z");
  return Number.isFinite(timestamp) && iso(timestamp / 1000)?.slice(0, 10) === date;
}

function archiveWeek(snapshot) {
  const window = object(snapshot.window);
  const candidates = [
    window.resets_at_iso, snapshot.generated_at, iso(number(window.resets_at)), iso(number(snapshot.generated_at_epoch)),
  ];
  for (const timestamp of candidates) {
    if (typeof timestamp === "string" && validWeek(timestamp.slice(0, 10))) return timestamp.slice(0, 10);
  }
  // A minimal snapshot is valid, including when older producers send no dates.
  return iso(Date.now() / 1000).slice(0, 10);
}

async function saveSnapshot(request, kv) {
  let snapshot;
  const invalid = "invalid snapshot JSON or missing device.id or totals";
  try {
    snapshot = JSON.parse(await readBody(request, MAX_BODY_BYTES, "snapshot exceeds 2 MiB"));
  } catch (error) {
    if (error instanceof RequestError) throw error;
    throw new RequestError(400, invalid);
  }
  if (!validSnapshot(snapshot)) throw new RequestError(400, invalid);
  const id = await sanitizeDeviceId(snapshot.device.id);
  const historyKey = `history:${archiveWeek(snapshot)}:${id}`;
  if (historyKey.length > 512) throw new RequestError(400, "device.id is too long for Workers KV");
  snapshot.device.id = id;
  const value = JSON.stringify(snapshot);
  await kv.put(historyKey, value, { expirationTtl: HISTORY_TTL });
  await kv.put("device:" + id, value);
  return json({ ok: true, device_id: id, saved: `device_${id}.json` });
}

async function listKeys(kv, prefix) {
  const names = [];
  let cursor;
  do {
    const page = await kv.list(cursor ? { prefix, cursor } : { prefix });
    for (const key of page.keys) names.push(key.name);
    if (page.list_complete) return names;
    if (!page.cursor || cursor === page.cursor) throw new Error("Invalid KV list cursor");
    cursor = page.cursor;
  } while (cursor);
  return names;
}

async function loadSnapshots(kv, prefix) {
  const keys = await listKeys(kv, prefix);
  return Promise.all(keys.map(key => kv.get(key).then(value => {
    try {
      return JSON.parse(value);
    } catch {
      // A stale, malformed or concurrently expired value should not hide other devices.
      return null;
    }
  })));
}

function envNumber(value, fallback) {
  if (typeof value === "string" && value.trim() !== "") return number(Number(value), fallback);
  return number(value, fallback);
}

function validLimit(value, incoming) {
  return Number.isFinite(value) && value > 0 && value <= 100 && (!incoming || value >= 1);
}

function normalizeConfig(value, defaultLimit, incoming = false) {
  if (!isObject(value)) throw new Error("config must be an object");
  const rules = !incoming && !Object.hasOwn(value, "members") ? {} : value.members;
  if (!isObject(rules)) throw new Error("members must be an object");
  const hasLimit = Object.hasOwn(value, "default_limit_percent");
  const limit = hasLimit ? value.default_limit_percent : defaultLimit;
  if (!validLimit(limit, incoming && hasLimit)) throw new Error("invalid default_limit_percent");
  const members = Object.create(null);
  for (const [id, rule] of Object.entries(rules)) {
    if (!id.trim() || !isObject(rule)) throw new Error("each device must have a member rule object");
    const normalized = {};
    for (const field of ["display_name", "group_as"]) {
      if (!Object.hasOwn(rule, field)) continue;
      if (typeof rule[field] !== "string") throw new Error(field + " must be a string");
      const label = rule[field].trim();
      if (label) normalized[field] = label;
    }
    if (rule.limit_percent != null) {
      if (!validLimit(rule.limit_percent, incoming)) throw new Error("invalid limit_percent");
      normalized.limit_percent = rule.limit_percent;
    }
    if (Object.keys(normalized).length) members[id] = normalized;
  }
  return { default_limit_percent: limit, members };
}

async function loadMembersConfig(env) {
  const stored = await env.QUOTA_KV.get("config:members");
  const input = stored ?? (env.MEMBERS_CONFIG_JSON || null);
  try {
    const value = typeof input === "string" ? JSON.parse(input) : input;
    return normalizeConfig(input === null ? {} : value, envNumber(env.MEMBER_LIMIT_PERCENT, 25));
  } catch {
    throw new RequestError(503, "invalid members configuration; check KV config:members or MEMBERS_CONFIG_JSON");
  }
}

function aggregationOptions(env, config) {
  return {
    defaultLimit: config.default_limit_percent,
    members: config.members,
    usdPerPercent: envNumber(env.USD_PER_PERCENT, null),
    warn: envNumber(env.WARN_THRESHOLD, 80),
    crit: envNumber(env.CRIT_THRESHOLD, 90),
    staleHours: envNumber(env.STALE_HOURS, 24),
  };
}

async function summary(env, week = null) {
  const prefix = week === null ? "device:" : `history:${week}:`;
  const snapshots = await loadSnapshots(env.QUOTA_KV, prefix);
  if (week !== null && !snapshots.some(validSnapshot)) throw new RequestError(404, "week not found");
  const data = aggregateSnapshots(snapshots, aggregationOptions(env, await loadMembersConfig(env)));
  if (week !== null) data.history_week = week;
  return data;
}

async function history(url, env) {
  const week = url.searchParams.get("week");
  if (week !== null) {
    if (!validWeek(week)) throw new RequestError(400, "week must be a valid YYYY-MM-DD date");
    return json(await summary(env, week));
  }
  const keys = await listKeys(env.QUOTA_KV, "history:");
  const weeks = new Set();
  for (const key of keys) {
    const [, date, id, extra] = key.split(":");
    if (id && extra === undefined && validWeek(date)) weeks.add(date);
  }
  return json({ weeks: [...weeks].sort().reverse() });
}

async function adminBody(request) {
  try {
    return JSON.parse(await readBody(request, MAX_CONFIG_BYTES, "request body exceeds 256 KiB"));
  } catch (error) {
    if (error instanceof RequestError) throw error;
    throw new RequestError(400, "invalid JSON body");
  }
}

async function membersConfig(request, env) {
  const kv = env.QUOTA_KV;
  if (request.method !== "GET") {
    const payload = await adminBody(request);
    let config;
    try {
      config = normalizeConfig(payload, envNumber(env.MEMBER_LIMIT_PERCENT, 25), true);
    } catch (error) {
      throw new RequestError(400, error.message);
    }
    const snapshots = await loadSnapshots(kv, "device:");
    const fresh = aggregateSnapshots(snapshots, aggregationOptions(env, config));
    await kv.put("config:members", JSON.stringify(config));
    return json({ ok: true, config, summary: fresh });
  }
  const [snapshots, config] = await Promise.all([loadSnapshots(kv, "device:"), loadMembersConfig(env)]);
  const raw = new Map(latestPerDevice(snapshots).map(({ device }) => [device.id, device.display_name]));
  const ungrouped = Object.fromEntries(Object.entries(config.members).map(([id, { group_as, ...rule }]) => [id, rule]));
  const options = { ...aggregationOptions(env, config), members: ungrouped };
  const data = aggregateSnapshots(snapshots, options);
  const devices = data.devices.map(row => {
    const name = raw.get(row.id);
    const rule = config.members[row.id] ?? {};
    return {
      id: row.id, raw_display_name: typeof name === "string" && name ? name : row.id,
      display_name: row.member_name, os: row.os, arch: row.arch, last_seen_iso: row.last_seen_iso,
      quota_points_used: row.quota_points_used, member_limit_percent: row.member_limit_percent,
      limit_status: row.limit_status, configured_display_name: rule.display_name ?? "",
      configured_limit_percent: rule.limit_percent ?? null, configured_group_as: rule.group_as ?? "",
    };
  });
  return json({ editable: true, config, devices });
}

async function deleteDevice(request, url, env) {
  let id;
  let payload = {};
  if (request.method === "POST") {
    payload = object(await adminBody(request));
    id = payload.device_id;
  } else {
    try {
      id = decodeURIComponent(url.pathname.slice(DEVICE_ROUTE.length));
    } catch {
      throw new RequestError(400, "invalid device_id");
    }
  }
  if (typeof id !== "string" || !DEVICE_ID.test(id)) throw new RequestError(400, "invalid device_id");
  const flag = name => url.searchParams.get(name) === "1" || payload[name] === true;
  const kv = env.QUOTA_KV;
  const [snapshots, config] = await Promise.all([loadSnapshots(kv, "device:"), loadMembersConfig(env)]);
  const remaining = snapshots.filter(snapshot => snapshot?.device?.id !== id);
  // A retry after removing the live device must not target a different, older active window.
  if (flag("include_current_history") && remaining.length < snapshots.length) {
    const { window } = activeWindow(latestPerDevice(snapshots), Date.now() / 1000);
    const resetDate = typeof window.resets_at_iso === "string" ? window.resets_at_iso.slice(0, 10) : null;
    const date = validWeek(resetDate) ? resetDate : iso(window.resets_at ?? window.end_epoch)?.slice(0, 10);
    if (validWeek(date)) await kv.delete(`history:${date}:${id}`);
  }
  if (flag("prune_config") && Object.hasOwn(config.members, id)) {
    delete config.members[id];
    await kv.put("config:members", JSON.stringify(config));
  }
  await kv.delete("device:" + id);
  // KV reads can still see the deleted key. Use the already loaded state for this response.
  return json({ ok: true, deleted: id, summary: aggregateSnapshots(remaining, aggregationOptions(env, config)) });
}

async function handleRequest(request, env) {
  const url = new URL(request.url);
  const path = url.pathname;
  const method = request.method;
  const token = typeof env.API_TOKEN === "string" ? env.API_TOKEN : "";
  const kv = env.QUOTA_KV;
  if (method === "OPTIONS" && path.startsWith("/api/")) {
    return new Response(null, { status: 204, headers: responseHeaders(CORS_HEADERS) });
  }
  if (method === "GET" && path === "/api/health") {
    return json({ status: "ok", runtime: "cloudflare-worker", auth_enabled: Boolean(token), kv_bound: Boolean(kv) });
  }
  if (method === "GET" && (path === "/" || path === "/dashboard")) return dashboard(request, url, token);
  if (method === "POST" && path === "/api/login") return login(request, url, token);
  if (method === "POST" && path === "/api/logout") {
    const cookie = authCookie(url, "", 0);
    return formPost(request) ? redirectHome(cookie) : json({ ok: true }, 200, { "Set-Cookie": cookie });
  }
  const deviceDelete = method === "DELETE" && path.startsWith(DEVICE_ROUTE);
  if (!deviceDelete && !DATA_ROUTE_METHODS.get(path)?.includes(method)) return json({ error: "not found" }, 404);
  if (token) {
    const candidates = [bearerToken(request)];
    if (path !== "/api/snapshot") candidates.push(url.searchParams.get("token"), cookieToken(request));
    const matches = await Promise.all(candidates.map(candidate => matchesToken(candidate, token)));
    if (!matches.some(Boolean)) return unauthorized();
  }
  if (!kv) return json({ error: "QUOTA_KV is not bound", hint: "Bind a Workers KV namespace as QUOTA_KV." }, 503);
  if (path === "/api/snapshot") return saveSnapshot(request, kv);
  if (path === "/api/history") return history(url, env);
  if (path === "/api/members-config") return membersConfig(request, env);
  if (deviceDelete || path === "/api/devices/delete") return deleteDevice(request, url, env);
  const data = await summary(env);
  return json(path === "/api/devices" ? { devices: data.devices, generated_at: data.generated_at } : data);
}

export default {
  async fetch(request, env, ctx) {
    try {
      return await handleRequest(request, env);
    } catch (error) {
      if (error instanceof RequestError) return json({ error: error.message }, error.status);
      return json({ error: "Worker operation failed; retry or check the KV binding." }, 503);
    }
  },
};
