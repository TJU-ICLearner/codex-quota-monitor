"""Generate the self-contained Codex team onboarding guide."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from html import escape
from math import isfinite
from pathlib import Path

from .dashboard import (
    _DASHBOARD_ACTIVITY_BODY,
    _DASHBOARD_ACTIVITY_CSS,
    _DASHBOARD_ACTIVITY_JS,
    _DASHBOARD_BODY,
    _DASHBOARD_CSS,
    _DASHBOARD_JS,
    _DASHBOARD_SHARED_JS,
    _html_document,
    _write_html,
    build_demo_summary,
)


_TITLE = "Codex 成员周额度监控 · 使用手册"
_DASHBOARD_URL = "https://codex-quota-monitor.xiaotianma.workers.dev"
_UNINSTALL_WINDOWS = r"powershell -ExecutionPolicy Bypass -File installers\setup-windows.ps1 -Uninstall"
_UNINSTALL_UNIX = "bash installers/setup-macos-linux.sh --uninstall"


def _dashboard_fragment(source: str, start: str, stop: str) -> str:
    """Include the dashboard's named chart sections without its page or API."""
    first = source.index(start)
    return source[first:source.index(stop, first)]


# Reuse the v1.5 renderer and styles verbatim so both views draw the same curves.
_PREVIEW_TREND_CSS = (
    _dashboard_fragment(_DASHBOARD_CSS, ".cqm-page .cqm-details {", ".cqm-footer {")
    + _dashboard_fragment(_DASHBOARD_CSS, ".cqm-trend-heading {", "@media (max-width: 820px)")
)
_PREVIEW_TREND_JS = (
    _dashboard_fragment(_DASHBOARD_JS, 'const svgNS =', 'const int =')
    + _dashboard_fragment(_DASHBOARD_JS, 'const stamp =', 'function cacheRate')
    + _dashboard_fragment(_DASHBOARD_JS, '// Fritsch–Carlson tangent limiter', 'const payload =')
    + _dashboard_fragment(_DASHBOARD_JS, 'let trendMode =', 'function updateCountdown')
)


def _preview_trend_panel(limit: float) -> str:
    # The native disclosure is open by default and remains collapsible.
    panel = _dashboard_fragment(_DASHBOARD_BODY, '<details id="timeline-details"', '<h3>校准诊断')
    panel = panel.replace('class="cqm-panel cqm-details">', 'class="cqm-panel cqm-details cqm-preview-trend" open>', 1)
    panel = panel.replace(
        '<div id="timeline" class="cqm-trend-host"></div>',
        '<div id="timeline" class="cqm-trend-host">'
        f'<noscript><p class="cqm-empty">{limit:g}% 成员红线。下方「7 天并发趋势数据」保留了各采样时段。</p></noscript>'
        '</div>',
        1,
    )
    return panel + "</details>"


_INTRO_CSS = """
.cqm-intro {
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
  --cqm-neutral: light-dark(#f1f5f9, #172235);
  --cqm-positive: light-dark(#087755, #6ee7b7);
  --cqm-crimson: light-dark(#b91c1c, #fca5a5);
  --cqm-amber: light-dark(#895608, #fbd38d);
  --cqm-remaining: light-dark(rgba(15, 23, 42, .07), rgba(255, 255, 255, .09));
  --cqm-residual: #f59e0b;
  --cqm-series-a: #3b82f6;
  --cqm-series-b: #8b5cf6;
  --cqm-series-c: #06b6d4;
  --cqm-series-d: #ec4899;
  --cqm-unknown: light-dark(#7d8da3,#9aabc3);
  --cqm-solo: light-dark(#0f766e,#5eead4);
  --cqm-elevation: 0 1px 2px light-dark(rgba(15,23,42,.04),rgba(0,0,0,.22));
  padding: 0 clamp(14px, 3vw, 44px) 48px;
  color: var(--cqm-ink);
  background: radial-gradient(ellipse 90% 340px at 50% -110px, var(--cqm-aura), transparent 72%), var(--cqm-canvas);
}
@media (prefers-color-scheme: dark) {
  .cqm-intro:not([data-cqm-theme]) { color-scheme: dark; }
}
.cqm-intro[data-cqm-theme="dark"] { color-scheme: dark; }
.cqm-intro[data-cqm-theme="light"] { color-scheme: light; }
.cqm-shell { max-width: 1120px; margin-inline: auto; }
.cqm-intro .cqm-panel, .cqm-window {
  background: var(--cqm-surface); border: 1px solid var(--cqm-line); border-radius: 16px;
  box-shadow: 0 1px 2px light-dark(rgba(15,23,42,.04), rgba(0,0,0,.22)),
    0 10px 28px -16px light-dark(rgba(15,23,42,.08), rgba(0,0,0,.7));
}
.cqm-intro :is(h1,h2,h3,h4) { letter-spacing: -.025em; }
.cqm-topbar {
  position: sticky; top: 0; z-index: 2; display: flex; min-width: 0; align-items: center;
  justify-content: space-between; gap: 10px; padding-block: 11px; border-bottom: 1px solid var(--cqm-line);
  background: color-mix(in srgb, var(--cqm-canvas) 92%, transparent); backdrop-filter: blur(16px);
}
.cqm-brand, .cqm-actions, .cqm-badges, .cqm-tabs { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
.cqm-brand { color: inherit; text-decoration: none; font-weight: 740; white-space: nowrap; }
.cqm-mark {
  display: grid; place-items: center; width: 34px; height: 34px; border-radius: 11px; color: white;
  background: linear-gradient(145deg,#3b82f6,#4f46e5 85%); box-shadow: 0 4px 12px -5px #4f46e5;
}
.cqm-mark svg { width: 21px; height: 21px; }
.cqm-topbar nav { display: flex; align-items: center; gap: 4px; min-width: 0; overflow-x: auto; scrollbar-width: thin; }
.cqm-topbar nav a {
  white-space: nowrap; padding: 6px 8px; border-radius: 7px; font-size: 12px;
  font-weight: 690; color: var(--cqm-muted); text-decoration: none;
}
.cqm-topbar nav a:hover, .cqm-topbar nav a:focus-visible { color: var(--cqm-accent-ink); background: var(--cqm-accent-bg); }
.cqm-theme {
  width: 34px; height: 34px; flex: 0 0 34px; padding: 0;
  border-radius: 50%; border-color: var(--cqm-line); background: var(--cqm-surface);
}
.cqm-theme svg { width: 16px; height: 16px; }
.cqm-theme [data-icon="sun"], .cqm-intro[data-theme-current="dark"] [data-icon="moon"] { display: none; }
.cqm-intro[data-theme-current="dark"] [data-icon="sun"] { display: block; }
.cqm-hero { display: grid; grid-template-columns: minmax(0, 1.52fr) minmax(0, 1fr); gap: 24px; align-items: center; padding: clamp(25px, 5vw, 66px) 0 14px; }
.cqm-hero h1 { max-width: 19em; font-size: clamp(29px, 4.2vw, 55px); line-height: 1.1; font-weight: 760; letter-spacing: -.055em; }
.cqm-hero h1 span { display: inline-block; }
.cqm-hero p { margin-top: 12px; }
.cqm-tagline { font-size: clamp(13px,1.4vw,17px); max-width: 52ch; color: var(--cqm-muted); }
.cqm-badges { margin-top: 15px; }
.cqm-badges .cqm-badge, .cqm-meta-pill { color: var(--cqm-accent-ink); background: var(--cqm-accent-bg); border-color: transparent; }
.cqm-callout h2 { font-size: 16px; }
.cqm-url {
  display: block; margin-top: 9px; color: var(--cqm-accent-ink); overflow-wrap: anywhere;
  font-weight: 680; font-size: 13px; text-underline-offset: 3px;
}
.cqm-inline-link { color: var(--cqm-accent-ink); text-underline-offset: 3px; }
.cqm-callout .cqm-actions { margin-top: 12px; }
.cqm-callout p { font-size: 12px; color: var(--cqm-muted); }
.cqm-primary {
  background: light-dark(#0f172a, #4446cf); color: #fff; border: 1px solid transparent;
  border-radius: 999px; padding: 7px 12px; font-size: 12px; text-decoration: none;
}
.cqm-primary:hover { background: light-dark(#24334c, #5054dc); border-color: transparent; }
.cqm-copy { white-space: nowrap; border-radius: 999px; padding: 5px 9px; font-size: 11.5px; }
.cqm-copy-status { color: var(--cqm-muted); font-size: 12px; }
.cqm-copy-status:empty { display: none; }
.cqm-guide-section { padding-top: clamp(26px, 4vw, 44px); scroll-margin-top: 108px; }
.cqm-section-head { margin-bottom: 13px; }
.cqm-section-head h2 { font-size: clamp(21px, 2.7vw, 32px); line-height: 1.2; }
.cqm-section-head p { color: var(--cqm-muted); margin-top: 5px; }
.cqm-subheading { margin: 19px 0 8px; font-size: 16px; }
.cqm-grid-2, .cqm-grid-3, .cqm-grid-4 { display: grid; gap: 10px; }
.cqm-grid-2 { grid-template-columns: repeat(2, minmax(0,1fr)); }
.cqm-grid-3 { grid-template-columns: repeat(3, minmax(0,1fr)); }
.cqm-grid-4 { grid-template-columns: repeat(4, minmax(0,1fr)); }
.cqm-guide-section p + p { margin-top: 6px; }
.cqm-card-copy p { color: var(--cqm-muted); margin-top: 7px; font-size: 13px; }
.cqm-card-copy svg { width: 22px; height: 22px; color: var(--cqm-accent-ink); margin-bottom: 5px; }
.cqm-equation {
  background: var(--cqm-neutral); padding: 8px 10px; border-radius: 8px;
  overflow-wrap: anywhere; font-size: 12px; line-height: 1.7;
}
.cqm-diagram { display: block; width: 100%; min-width: 720px; }
.cqm-diagram .node { fill: var(--cqm-neutral); stroke: var(--cqm-line); }
.cqm-diagram .primary-node { fill: var(--cqm-accent-bg); stroke: color-mix(in srgb,var(--cqm-accent) 22%,var(--cqm-line)); }
.cqm-diagram .connector { fill: none; stroke: var(--cqm-accent); stroke-width: 2; }
.cqm-diagram .fallback { stroke: var(--cqm-muted); stroke-dasharray: 4 3; }
.cqm-diagram .arrow { fill: var(--cqm-accent); }
.cqm-diagram .title { fill: var(--cqm-ink); font: 700 17px system-ui,sans-serif; }
.cqm-diagram .caption { fill: var(--cqm-muted); font: 13px system-ui,sans-serif; }
.cqm-privacy-list { margin: 8px 0 0; padding-inline-start: 18px; color: var(--cqm-muted); }
.cqm-privacy-id { color: var(--cqm-positive); }
.cqm-privacy-restricted { color: var(--cqm-crimson); }
.cqm-status-card .cqm-member-track { margin: 6px 0; }
.cqm-intro [data-member-status="ok"] { --cqm-status-color: var(--cqm-positive); }
.cqm-intro [data-member-status="pace"] { --cqm-status-color: var(--cqm-amber); }
.cqm-intro [data-member-status="approaching"] { --cqm-status-color: light-dark(#ac4318,#fdba9b); }
.cqm-intro [data-member-status="exceeded"] { --cqm-status-color: var(--cqm-crimson); }
.cqm-intro .cqm-member-track { padding-top: 19px; --cqm-member-line: light-dark(#dc2626,#fb9191); }
.cqm-intro .cqm-member-rail { height: 14px; overflow: visible; border-radius: 999px; box-shadow: inset 0 1px 2px rgba(15,23,42,.09); }
.cqm-intro .cqm-member-fill { border-radius: 999px; box-shadow: inset 0 1px 1px rgba(255,255,255,.33); }
.cqm-intro :is([data-member-status="exceeded"],[data-member-status="approaching"]) .cqm-member-fill {
  box-shadow: inset 0 1px 1px rgba(255,255,255,.33), 0 0 12px rgba(239,68,68,.35);
}
.cqm-intro .cqm-red-marker { inset-block: 14px -2px; }
.cqm-intro .cqm-red-label { background: var(--cqm-surface); }
.cqm-simulator { margin-top: 13px; }
.cqm-sim-controls { margin-block: 10px; }
.cqm-slider { display: grid; grid-template-columns: minmax(0,1.1fr) minmax(48px,1fr) 52px; gap: 6px; align-items: center; font-size: 12px; }
.cqm-slider input { width: 100%; min-width: 0; margin: 0; accent-color: var(--cqm-accent); cursor: pointer; }
.cqm-slider output { text-align: right; color: var(--cqm-accent-ink); font-weight: 700; }
.cqm-sim-member { padding: 10px 12px; border: 1px solid var(--cqm-line); border-radius: 13px; min-width: 0; }
.cqm-sim-member[data-member-status="exceeded"] { background: color-mix(in srgb,#ef4444 6%,var(--cqm-surface)); border-color: color-mix(in srgb,#ef4444 32%,var(--cqm-line)); }
.cqm-sim-member[data-member-status="approaching"] { background: color-mix(in srgb,#f97316 5%,var(--cqm-surface)); }
.cqm-sim-member h4 { margin: 0; overflow-wrap: anywhere; }
.cqm-sim-result { display: flex; gap: 5px 8px; flex-wrap: wrap; align-items: center; margin-top: 8px; }
.cqm-sim-result strong { color: var(--cqm-status-color); font-size: 17px; letter-spacing: -.04em; }
.cqm-sim-result small { color: var(--cqm-muted); }
.cqm-sim-summary { display: flex; flex-wrap: wrap; gap: 5px 10px; padding-top: 9px; font-size: 12px; font-weight: 680; }
.cqm-simulator .cqm-bar { margin-top: 7px; height: 8px; border-radius: 999px; }
.cqm-rule strong { color: var(--cqm-ink); }
.cqm-steps { display: grid; gap: 9px; margin-top: 13px; }
.cqm-step h3 { font-size: 16px; }
.cqm-step h4 { margin: 9px 0 4px; }
.cqm-step p, .cqm-step li { color: var(--cqm-muted); }
.cqm-step p { margin-top: 5px; }
.cqm-step ol { padding-inline-start: 19px; margin: 6px 0; }
.cqm-tabs { margin-block: 10px; }
.cqm-tabs button { padding: 6px 10px; font-size: 12px; }
.cqm-tabs [aria-selected="true"] { color: var(--cqm-accent-ink); border-color: var(--cqm-accent); background: var(--cqm-accent-bg); }
.cqm-codebox {
  display: flex; flex-wrap: wrap; gap: 6px; align-items: flex-start;
  margin-top: 7px; padding: 7px; border-radius: 9px; background: var(--cqm-neutral);
}
.cqm-codebox pre { margin: 0; padding: 5px; flex: 1 1 160px; min-width: 0; overflow-x: auto; }
.cqm-codebox .cqm-copy { margin-inline-start: auto; }
.cqm-window { overflow: hidden; }
.cqm-address { display: flex; align-items: center; gap: 9px; padding: 8px 10px; border-bottom: 1px solid var(--cqm-line); background: var(--cqm-surface); }
.cqm-address code {
  border: 1px solid var(--cqm-line); background: var(--cqm-neutral); border-radius: 999px;
  padding: 4px 8px; font-size: 11px; overflow-wrap: anywhere; min-width: 0; flex: 1;
}
.cqm-window-dots { display: flex; gap: 4px; }
.cqm-window-dots i { width: 6px; height: 6px; background: var(--cqm-muted); opacity: .5; border-radius: 50%; }
.cqm-preview {
  padding: clamp(12px, 2.5vw, 28px); background:
  radial-gradient(ellipse 90% 300px at 50% -100px,var(--cqm-aura),transparent 72%),var(--cqm-canvas);
}
.cqm-preview-header, .cqm-preview-identity, .cqm-preview-metrics, .cqm-preview-meta {
  display: flex; align-items: center; flex-wrap: wrap; gap: 5px 8px; min-width: 0;
}
.cqm-preview-header { justify-content: space-between; margin-bottom: 12px; gap: 9px 14px; }
.cqm-preview-header h3 { font-size: clamp(17px, 2vw, 23px); }
.cqm-preview-header p { font-size: 12px; color: var(--cqm-muted); }
.cqm-preview .cqm-panel { padding: 12px; }
.cqm-preview .cqm-preview-trend { margin-top: 10px; padding-block: 0 12px; }
.cqm-preview .cqm-preview-trend:not([open]) { padding-bottom: 0; }
.cqm-preview .cqm-section-heading { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 7px 12px; margin-bottom: 9px; }
.cqm-preview .cqm-section-heading h2 { font-size: 16px; }
.cqm-preview-trend .cqm-section-heading p, .cqm-preview-trend .cqm-footnote { font-size: 11.5px; }
.cqm-preview-trend .cqm-labeled-key { display: flex; gap: 6px; align-items: center; min-width: 0; overflow-wrap: anywhere; }
.cqm-preview .cqm-activity .cqm-footnote { font-size: 11.5px; }
.cqm-preview .cqm-activity-tabs .cqm-action { padding: 6px 11px; border-radius: 999px; }
.cqm-preview-kpis { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 8px; }
.cqm-preview-kpi h4 { margin: 0; color: var(--cqm-muted); font-size: 12px; }
.cqm-preview-kpi strong { display: block; margin-block: 4px; font-size: clamp(21px,3vw,30px); letter-spacing: -.04em; line-height: 1.2; }
.cqm-preview-kpi .cqm-preview-health { color: var(--cqm-status-color); font-size: clamp(13px,2vw,18px); }
.cqm-preview-kpi p, .cqm-preview-calibration { font-size: 11.5px; color: var(--cqm-muted); }
.cqm-preview-kpi .cqm-bar { height: 8px; margin-bottom: 5px; border-radius: 999px; }
.cqm-preview-group, .cqm-preview-secondary, .cqm-preview-drawer { margin-top: 10px; }
.cqm-preview-group > h4, .cqm-preview-secondary h4 { margin: 0 0 8px; font-size: 14px; }
.cqm-preview-rows { display: grid; gap: 6px; }
.cqm-preview-member {
  padding: 10px 12px; border-radius: 13px; border: 1px solid var(--cqm-line); min-width: 0;
  display: grid; grid-template-columns: minmax(0,1fr) auto; align-items: center; gap: 5px 8px;
}
.cqm-preview-member[data-member-status="exceeded"] {
  border-color: transparent;
  background: linear-gradient(light-dark(#fff7f7,#211b27),light-dark(#fff7f7,#211b27)) padding-box,
    linear-gradient(105deg,rgba(239,68,68,.54),rgba(239,68,68,.1)) border-box;
}
.cqm-preview-member[data-member-status="approaching"] {
  border-color: color-mix(in srgb,#f97316 22%,var(--cqm-line));
  background: linear-gradient(105deg,color-mix(in srgb,#f97316 6%,var(--cqm-surface)),transparent 80%);
}
.cqm-preview-identity { flex-wrap: nowrap; }
.cqm-preview-avatar {
  flex: 0 0 32px; height: 32px; border-radius: 50%; display: grid; place-items: center;
  background: color-mix(in srgb,var(--cqm-status-color) 13%,var(--cqm-neutral)); color: var(--cqm-status-color);
  font-weight: 740;
}
.cqm-preview-identity h5 { margin: 0; font-size: 14px; overflow-wrap: anywhere; }
.cqm-preview-os { background: var(--cqm-neutral); color: var(--cqm-muted); }
.cqm-preview-value { text-align: right; white-space: nowrap; font-size: 11px; color: var(--cqm-muted); }
.cqm-preview-value strong { margin-inline-end: 3px; font-size: 22px; line-height: 1; color: var(--cqm-status-color); }
.cqm-preview-member .cqm-member-track { grid-column: 1 / -1; padding-bottom: 13px; }
.cqm-preview-member .cqm-red-marker { inset-block-end: 11px; }
.cqm-preview-scale {
  position: absolute; inset: auto 0 0; font-size: 9px; line-height: 1.2; color: var(--cqm-muted);
}
.cqm-preview-scale span:nth-child(2) { position: absolute; left: clamp(35px,var(--cqm-red-position),calc(100% - 35px)); transform: translateX(-50%); }
.cqm-preview-scale span:last-child { float: right; }
.cqm-preview-meta { grid-column: 1 / -1; font-size: 11.5px; color: var(--cqm-muted); gap: 2px 5px; }
.cqm-preview-meta span:not(:last-child)::after { content: " ·"; margin-inline-start: 4px; }
.cqm-preview-meta .cqm-preview-pace { color: var(--cqm-amber); }
.cqm-preview-secondary { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 8px; }
.cqm-preview-breakdown { display: grid; grid-template-columns: minmax(68px,116px) minmax(0,1fr); align-items: center; gap: 5px; }
.cqm-preview-breakdown svg { display: block; width: 100%; }
.cqm-preview-donut-total { fill: var(--cqm-ink); font-size: 16px; font-weight: 740; letter-spacing: -.5px; }
.cqm-preview-donut-label { fill: var(--cqm-muted); font-size: 5px; }
.cqm-preview-legend, .cqm-preview-alerts { display: grid; gap: 4px; list-style: none; padding: 0; margin: 0; font-size: 11px; }
.cqm-preview-legend li, .cqm-preview-alerts li {
  display: flex; align-items: baseline; gap: 5px; padding: 4px 6px; min-width: 0;
  overflow-wrap: anywhere; border-radius: 7px; background: var(--cqm-neutral);
}
.cqm-preview-legend strong { margin-inline-start: auto; white-space: nowrap; }
.cqm-preview-dot { width: 6px; height: 6px; flex: 0 0 6px; border-radius: 50%; align-self: center; }
.cqm-preview-alerts [data-level="critical"] { color: var(--cqm-crimson); }
.cqm-preview-alerts [data-level="warning"] { color: var(--cqm-amber); }
.cqm-preview-alerts strong { white-space: nowrap; }
.cqm-preview-calibration { margin-top: 8px; }
.cqm-preview-drawer summary { cursor: pointer; font-size: 13px; font-weight: 700; }
.cqm-preview-table { width: 100%; border-collapse: collapse; margin-top: 7px; text-align: left; font-size: 11.5px; }
.cqm-preview-table :is(th,td) { padding: 5px; border-bottom: 1px solid var(--cqm-line); white-space: nowrap; }
@media (max-width: 670px) {
  .cqm-preview-kpis { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .cqm-preview-secondary { grid-template-columns: minmax(0,1fr); }
  .cqm-preview-member { padding: 7px 8px; }
  .cqm-preview-identity h5 { flex-basis: 100%; }
  .cqm-preview-header .cqm-brand { white-space: normal; }
  .cqm-preview-value small { display: block; }
}
.cqm-faq { display: grid; gap: 7px; }
.cqm-intro .cqm-faq details { padding: 0 13px; }
.cqm-faq details[open] { padding-bottom: 12px; }
.cqm-faq summary { display: flex; align-items: center; gap: 8px; padding: 11px 0; cursor: pointer; list-style: none; font-weight: 700; }
.cqm-faq summary::-webkit-details-marker { display: none; }
.cqm-faq summary svg { margin-left: auto; width: 15px; height: 15px; flex: 0 0 15px; color: var(--cqm-muted); transition: transform .18s; }
.cqm-faq details[open] summary svg { transform: rotate(180deg); }
.cqm-faq details p { color: var(--cqm-muted); }
@media (max-width: 780px) {
  .cqm-hero { grid-template-columns: minmax(0,1fr); gap: 14px; }
  .cqm-topbar { display: grid; grid-template-columns: minmax(0,1fr) auto; gap: 5px 10px; }
  .cqm-topbar nav { grid-row: 2; grid-column: 1 / -1; }
  .cqm-topbar .cqm-theme { grid-row: 1; grid-column: 2; }
  .cqm-grid-4, .cqm-grid-3 { grid-template-columns: repeat(2,minmax(0,1fr)); }
}
@media (max-width: 510px) {
  .cqm-topbar nav { flex-wrap: wrap; gap: 2px; overflow: visible; }
  .cqm-topbar nav a { padding: 5px; font-size: 11px; }
  .cqm-grid-3, .cqm-grid-2, .cqm-sim-controls { grid-template-columns: minmax(0,1fr); }
  .cqm-grid-4 { gap: 7px; }
  .cqm-grid-4 .cqm-panel { padding: 9px; }
  .cqm-grid-4 h3 { font-size: 13px; }
  .cqm-grid-4 p { font-size: 12px; }
  .cqm-preview { padding-inline: 8px; }
  .cqm-preview .cqm-activity { padding: 7px; }
  .cqm-window-dots { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  .cqm-intro * { transition: none !important; }
}
"""

_INTRO_BODY = """
<main class="cqm-page cqm-intro" id="team-guide">
 <div class="cqm-shell">
  <header class="cqm-topbar">
    <a href="#guide-top" class="cqm-brand">
      <span class="cqm-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18h16M6 14l4-5 4 3 4-7m-3 0h3v3"/></svg></span>
      Codex 周额度
    </a>
    <nav aria-label="指南章节">
      <a href="#principles">监控原理</a><a href="#redline">25% 红线机制</a><a href="#onboarding">使用规则与接入</a><a href="#reference">参考网页样例</a><a href="#faq">常见问题</a>
    </nav>
    <button id="guide-theme" type="button" class="cqm-theme" aria-label="切换深色主题" title="切换深色主题">
      <svg data-icon="moon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20.6 15.2A8.7 8.7 0 0 1 8.8 3.4a9 9 0 1 0 11.8 11.8Z"/></svg>
      <svg data-icon="sun" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>
    </button>
  </header>

  <header id="guide-top" class="cqm-hero">
    <div>
      <h1><span>Codex 成员周额度监控</span> <span>· 使用手册</span></h1>
      <p class="cqm-tagline">多人共享同一账号，按成员清晰算账、守住 25% 周额度红线、绝不触碰任何对话与代码隐私。</p>
      <div class="cqm-badges">
        <span class="cqm-badge">一台设备 = 一位成员</span><span class="cqm-badge">25% 单成员红线渐变预警</span>
        <span class="cqm-badge">跨外网浏览器直看</span><span class="cqm-badge">每 15 分钟无感静默上报</span><span class="cqm-badge">100% 零正文隐私保护</span>
      </div>
    </div>
    <aside class="cqm-panel cqm-callout" aria-label="团队看板入口">
      <h2>团队看板入口</h2>
      <a class="cqm-url cqm-code" id="team-url" href="__URL__">__URL__</a>
      <p>访问口令请向管理员获取（本手册不含明文口令，可放心群内转发）。</p>
      <div class="cqm-actions"><a class="cqm-button cqm-primary" href="__URL__">打开团队看板</a><button class="cqm-copy" type="button" data-copy="team-url">复制网址</button></div>
      <p class="cqm-copy-status" role="status"></p>
    </aside>
  </header>

  <section id="principles" class="cqm-guide-section" aria-labelledby="principles-title">
    <header class="cqm-section-head">
      <h2 id="principles-title">多成员并发为什么不会串账？</h2>
      <p>账号官方水位提供总量，本机用量提供分摊权重。看板里的成员用量是按这两类数据算出的估计值。</p>
    </header>
    <div class="cqm-grid-3 cqm-card-copy">
      <article class="cqm-panel">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19h16M5 15l5-6 5 2 4-6M5 10l3-3m7 8 4-3"/></svg>
        <h3>并发串账</h3><p>多台 Windows / Mac 同时运行，官方周额度可能从 20% 跳到 38%。每台电脑看到的都是同一个账号的总水位。</p>
      </article>
      <article class="cqm-panel">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M4 18h5M4 12h11M4 6h16"/></svg>
        <h3>裸 Token 失真</h3><p>以 GPT‑5.4 的权重为例，未命中输入的每 Token 成本约是缓存命中输入的 10 倍，输出约是 60 倍。</p>
      </article>
      <article class="cqm-panel">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><rect x="3" y="4" width="13" height="12" rx="2"/><rect x="16" y="9" width="5" height="11" rx="1"/><path d="M3 8h13m-8 11h4"/></svg>
        <h3>网页 / 手机端黑盒</h3><p>ChatGPT 网页版和手机 App 的活动不写入本地 Codex 日志，未采集的用量由校准后的残差估算。</p>
      </article>
    </div>

    <h3 class="cqm-subheading">从本机用量折算到账号百分点</h3>
    <div class="cqm-grid-3 cqm-card-copy">
      <article class="cqm-panel">
        <h3>等价加权成本 C<sub>i</sub></h3>
        <p class="cqm-equation">C<sub>i</sub> = ∑ (未命中输入 × p<sub>in</sub> + 缓存命中输入 × p<sub>hit</sub> + 缓存写入 × p<sub>write</sub> + 计费输出 × p<sub>out</sub>)</p>
        <p>只统计本机 <code class="cqm-code">~/.codex/sessions/*.jsonl</code> 当前七天窗口的去重轮次。按模型权重折算，推理 Token 已计入输出时不会重复计算。等价成本用于分摊额度。</p>
      </article>
      <article class="cqm-panel">
        <h3>并发按比例分摊</h3>
        <p class="cqm-equation">占已监控池 = C<sub>i</sub> / ∑ C<sub>j</sub><br>成员百分点 U<sub>i</sub> = U<sub>monitored</sub> × C<sub>i</sub> / ∑ C<sub>j</sub></p>
        <p>如果某成员占加权成本的 30%，且已监控池消耗账号的 50%，该成员就消耗账号总周额度的 15 个百分点。</p>
      </article>
      <article class="cqm-panel">
        <h3>单机校准与残差</h3>
        <p class="cqm-equation">k = ∑ ΔC / ∑ ΔU<br>U<sub>residual</sub> = max(0, U<sub>total</sub> − ∑ C<sub>j</sub> / k)</p>
        <p>当采样区间内仅观测到一名成员有用量且官方水位上涨至少 1 个百分点，系统用这些区间拟合每 1 个百分点对应的等价成本 k。单机样本不足时，先按成本分摊官方用量，残差标记为待校准。</p>
      </article>
    </div>

    <h3 class="cqm-subheading">从成员电脑到团队看板</h3>
    <div class="cqm-panel cqm-scroll" tabindex="0" aria-label="系统架构图，可横向滚动">
      <svg class="cqm-diagram" viewBox="0 0 1040 225" role="img" aria-labelledby="architecture-svg-title architecture-svg-desc">
        <title id="architecture-svg-title">本机采集、HTTPS 上报和浏览器查看</title>
        <desc id="architecture-svg-desc">Windows 和 Mac 成员设备按十五分钟采集数值快照，经 HTTPS 和 Bearer 鉴权写入 Cloudflare Workers 与 KV，成员凭口令登录浏览器看板。共享目录可作为备选。</desc>
        <defs><marker id="guide-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path class="arrow" d="M0 0l8 4-8 4z"/></marker></defs>
        <path class="connector" marker-end="url(#guide-arrow)" d="M235 86h29m222 0h37m243 0h42"/>
        <path class="connector fallback" marker-end="url(#guide-arrow)" d="M375 134v49h151"/>
        <path class="connector fallback" marker-end="url(#guide-arrow)" d="M762 183h37v-49"/>
        <rect class="node" x="10" y="31" width="225" height="105" rx="12"/>
        <text class="title" x="27" y="59">成员设备</text>
        <text class="caption" x="27" y="84">Windows 台式机 · Windows 笔记本</text>
        <text class="caption" x="27" y="106">Mac 主力机 · Linux 工作机</text>
        <rect class="node" x="267" y="31" width="220" height="105" rx="12"/>
        <text class="title" x="283" y="59">Python 零依赖采集器</text>
        <text class="caption" x="283" y="84">仅提取数值 · 每 15 分钟</text>
        <text class="caption" x="283" y="106">小型 JSON 快照，常见约 5 KB</text>
        <rect class="primary-node" x="528" y="22" width="238" height="122" rx="12"/>
        <text class="title" x="544" y="53">Cloudflare Workers + KV</text>
        <text class="caption" x="544" y="77">HTTPS 加密上报 · Bearer 口令</text>
        <text class="caption" x="544" y="98">可用免费层 · 无需自备服务器</text>
        <text class="caption" x="544" y="119">按周归档 · 保留 90 天</text>
        <rect class="node" x="812" y="31" width="218" height="105" rx="12"/>
        <text class="title" x="828" y="59">手机 / 电脑浏览器</text>
        <text class="caption" x="828" y="84">统一网址 · 口令登录与 Cookie</text>
        <text class="caption" x="828" y="106">25% 红线 · 一键复制群播报</text>
        <rect class="node" x="528" y="153" width="238" height="58" rx="12"/>
        <text class="caption" x="545" y="177">备选：共享目录同步 JSON</text>
        <text class="caption" x="545" y="196">团队汇总后生成离线看板</text>
      </svg>
    </div>

    <h3 class="cqm-subheading">隐私保护范围</h3>
    <div class="cqm-grid-2">
      <article class="cqm-panel">
        <h3 class="cqm-privacy-id">只读取并上报什么</h3>
        <ul class="cqm-privacy-list"><li>Token 数值统计、模型名称和时间戳</li><li>官方额度水位百分比、你填写的成员名</li><li>用于识别账号及设备的脱敏指纹</li></ul>
      </article>
      <article class="cqm-panel">
        <h3 class="cqm-privacy-restricted">跳过正文，快照与传输中不保留</h3>
        <ul class="cqm-privacy-list"><li>对话正文、提示词、代码片段、工具输出</li><li>本地项目路径 <code class="cqm-code">cwd</code>、原始账号 ID 或密码</li><li>账号 ID 只在本机生成脱敏指纹，上传口令单独用于鉴权</li></ul>
      </article>
    </div>
  </section>

  <section id="redline" class="cqm-guide-section" aria-labelledby="redline-title">
    <header class="cqm-section-head">
      <h2 id="redline-title">25% 成员周额度红线怎么判定？</h2>
      <p>红线是全账号总周额度的 25%，每位成员分别计算。橙色和红色优先标记当前用量，琥珀色提示按当前用量外推的风险。</p>
    </header>
    <div class="cqm-grid-4 cqm-card-copy">
      <article class="cqm-panel cqm-status-card" data-rule-demo="6.6"><h3>🟢 安全区</h3><div data-rule-track></div><p>低于 20% 且预计低于红线。看板同时显示剩余日均可用额度。</p></article>
      <article class="cqm-panel cqm-status-card" data-rule-demo="16.4"><h3>🟡 节奏预警</h3><div data-rule-track></div><p>过了 12 小时才开始外推。已经过 4.5 天时用了 16.4%，按当前节奏预计达 25.5%。</p></article>
      <article class="cqm-panel cqm-status-card" data-rule-demo="22.6"><h3>🟠 逼近红线</h3><div data-rule-track></div><p>当前用量从 20% 到不足 25%。已用 22.6% 时距离红线还剩 2.4 个百分点。</p></article>
      <article class="cqm-panel cqm-status-card" data-rule-demo="27.4"><h3>🔴 超限警报</h3><div data-rule-track></div><p>当前用量达到 25% 或更高。27.4% 会显示深红色及「超限 +2.4%」。</p></article>
    </div>
    <section class="cqm-panel cqm-simulator" aria-labelledby="sim-title">
      <header class="cqm-section-head"><h3 id="sim-title">25% 红线渐变模拟器</h3><p>调整四位成员的等价成本、官方水位、红线或校准系数。进度按已过 4.5 天外推，仅影响下方示例。</p></header>
      <div class="cqm-grid-3 cqm-sim-controls cqm-number">
        <label class="cqm-slider" for="sim-official"><span>官方周额度已用 (%)</span><input id="sim-official" type="range" min="0" max="100" step="0.1" value="78"><output for="sim-official" id="sim-official-value">78.0%</output></label>
        <label class="cqm-slider" for="sim-limit"><span>单成员红线 (%)</span><input id="sim-limit" type="range" min="5" max="100" step="1" value="25"><output for="sim-limit" id="sim-limit-value">25%</output></label>
        <label class="cqm-slider" for="sim-k"><span>校准系数 k（$/百分点）</span><input id="sim-k" type="range" min="0.1" max="2" step="0.005" value="0.625"><output for="sim-k" id="sim-k-value">$0.625</output></label>
      </div>
      <div id="sim-members" class="cqm-grid-2 cqm-number"><p>默认示例为 78.0% 官方周用量、25% 红线及 5.0% 残差。下方参考网页保留四位成员的完整示例。</p></div>
      <div class="cqm-sim-summary cqm-number" id="sim-note" aria-live="polite"></div>
      <div class="cqm-bar" id="sim-bar"></div>
    </section>
  </section>

  <section id="onboarding" class="cqm-guide-section" aria-labelledby="onboarding-title">
    <header class="cqm-section-head"><h2 id="onboarding-title">团队使用规则与三步接入</h2></header>
    <div class="cqm-grid-4 cqm-card-copy">
      <article class="cqm-panel cqm-rule"><h3>一设备一中文名</h3><p>一台设备对应一名成员。多台 Windows 请各自命名，例如 <strong>张三-Win台式机</strong>、<strong>李四-Win笔记本</strong>，避免重名覆盖。</p></article>
      <article class="cqm-panel cqm-rule"><h3>守住 25%</h3><p>每位成员的消耗控制在总周额度的 25% 以内。看到节奏预警或逼近红线时，主动压缩长上下文、减少高消耗请求或错峰使用。</p></article>
      <article class="cqm-panel cqm-rule"><h3>保持后台上报</h3><p>定时任务默认每 15 分钟静默上报。成员超过 24 小时未同步时，请检查设备、登录状态和网络，避免汇总失真。</p></article>
      <article class="cqm-panel cqm-rule"><h3>合理使用网页和手机端</h3><p>这类用量在校准后进入团队可见的「未统计残差」，和其他未安装采集器的用量一起估算。</p></article>
    </div>
    <div class="cqm-steps">
      <article class="cqm-panel cqm-step">
        <h3>1. 获取工具包</h3>
        <p>安装前请向管理员领取完整工具包，或在 <a class="cqm-inline-link" href="https://github.com/TJU-ICLearner/codex-quota-monitor">项目仓库</a>下载 ZIP。解压后保留目录结构，确认已安装 Python 3.9 或更高版本。Windows 可在终端运行以下命令安装 Python。</p>
        __PYTHON__
        <p class="cqm-copy-status" role="status"></p>
      </article>
      <article class="cqm-panel cqm-step">
        <h3>2. 运行安装脚本</h3>
        <div class="cqm-tabs" id="setup-tabs" role="tablist" aria-label="选择接入方式" hidden>
          <button type="button" id="tab-windows" role="tab" aria-selected="true" aria-controls="guide-windows">Windows</button>
          <button type="button" id="tab-macos" role="tab" aria-selected="false" aria-controls="guide-macos" tabindex="-1">macOS</button>
          <button type="button" id="tab-linux" role="tab" aria-selected="false" aria-controls="guide-linux" tabindex="-1">Linux</button>
          <button type="button" id="tab-cli" role="tab" aria-selected="false" aria-controls="guide-cli" tabindex="-1">高级 CLI</button>
        </div>
        __TABS__
        <p class="cqm-copy-status" role="status"></p>
      </article>
      <article class="cqm-panel cqm-step">
        <h3>3. 查看全员看板</h3>
        <p>在手机或电脑打开 <a href="__URL__" class="cqm-inline-link">团队看板</a>，输入管理员提供的访问口令。浏览器会保留登录态。右上角「复制群播报」会整理账号总量、重置倒计时、成员红线状态和残差，复制后可按需发到群里。</p>
      </article>
    </div>
  </section>

  <section id="reference" class="cqm-guide-section" aria-labelledby="reference-title">
    <header class="cqm-section-head"><h2 id="reference-title">参考网页样例</h2><p>此处展示随手册保存的示例数据。要试调红线，可返回上方模拟器。查看实时用量请打开团队网址。</p></header>
    <div class="cqm-window" id="preview">
      <div class="cqm-address"><span class="cqm-window-dots" aria-hidden="true"><i></i><i></i><i></i></span><code class="cqm-code">__URL__</code><span class="cqm-badge cqm-meta-pill">离线预览</span></div>
      __PREVIEW__
    </div>
  </section>

  <section id="faq" class="cqm-guide-section" aria-labelledby="faq-title">
    <header class="cqm-section-head"><h2 id="faq-title">成员常见问题</h2></header>
    <div class="cqm-faq">__FAQ__</div>
  </section>
 </div>
</main>
"""

_INTRO_JS = """
const guide = get("team-guide");
const guideTheme = get("guide-theme");
const systemTheme = matchMedia("(prefers-color-scheme: dark)");

function syncTheme() {
  const theme = guide.dataset.cqmTheme ?? (systemTheme.matches ? "dark" : "light");
  guide.dataset.themeCurrent = theme;
  const label = theme === "dark" ? "切换浅色主题" : "切换深色主题";
  guideTheme.setAttribute("aria-label", label);
  guideTheme.title = label;
}

guideTheme.addEventListener("click", () => {
  guide.dataset.cqmTheme = guide.dataset.themeCurrent === "dark" ? "light" : "dark";
  syncTheme();
});
systemTheme.addEventListener("change", syncTheme);
syncTheme();

const data = JSON.parse(get("cqm-data").textContent);
get("sim-members").replaceChildren();
const simInputs = data.simulator.map((sample, index) => {
  const host = element("article", null, "cqm-sim-member");
  const name = element("h4", memberName(sample));
  const os = element("span", sample.os === "Darwin" ? "macOS" : sample.os, "cqm-badge cqm-muted");
  const heading = element("div", null, "cqm-badges");
  heading.style.marginTop = "0";
  heading.append(name, os);
  const slider = element("label", null, "cqm-slider");
  const input = element("input");
  Object.assign(input, {id: "sim-member-" + index, type: "range", min: 0, max: 40,
    step: 0.001, value: sample.weighted_cost_usd});
  input.setAttribute("aria-label", memberName(sample) + " 等价成本");
  const output = element("output");
  output.setAttribute("for", input.id);
  slider.append(element("span", "等价成本 ($)"), input, output);
  const track = element("div");
  const result = element("div", null, "cqm-sim-result");
  host.append(heading, slider, track, result);
  get("sim-members").append(host);
  return {host, input, output, track, result};
});

const controls = {official: get("sim-official"), limit: get("sim-limit"), k: get("sim-k")};
function updateSimulator() {
  const official = controls.official.valueAsNumber;
  const limit = controls.limit.valueAsNumber;
  const k = controls.k.valueAsNumber;
  const costs = simInputs.map(({input}) => input.valueAsNumber);
  const total = costs.reduce((sum, cost) => sum + cost, 0);
  const monitored = Math.min(official, total / k);
  const residual = Math.max(0, official - monitored);
  const allocated = costs.map((cost) => total > 0 ? monitored * cost / total : 0);
  const maxUsed = Math.max(...allocated);

  get("sim-official-value").value = percent(official);
  get("sim-limit-value").value = limitText(limit);
  get("sim-k-value").value = "$" + k.toFixed(3);
  const plans = simInputs.map(({host, output, track, result}, index) => {
    const quota = allocated[index];
    const plan = memberPlan({quota_points_used: quota}, limit, limit, 4.5, 2.5, official);
    output.value = "$" + costs[index].toFixed(2);
    host.dataset.memberStatus = plan.state;
    track.replaceChildren(memberTrack(plan, maxUsed));
    const note = plan.state === "exceeded" ? "超额 " + percent(quota - limit)
      : "剩 " + percent(plan.remaining) + " · "
        + (plan.state === "pace" ? "预计达 " + percent(plan.projected) : "日均可用 " + percent(plan.daily) + "/天");
    result.replaceChildren(element("strong", percent(quota)), memberBadge(plan), element("small", note));
    return {name: memberName(data.simulator[index]), points: quota, width: quota, color: deviceColor(index)};
  });
  plans.push({name: "Web / App 残差", points: residual, width: residual, color: "var(--cqm-residual)"});
  weeklyBar(get("sim-bar"), {used: official, parts: plans});
  get("sim-note").replaceChildren(element("span", "官方已用 " + percent(official)),
    element("span", "已监控 " + percent(monitored)), element("span", "Web / App 残差 " + percent(residual)));
}

document.querySelectorAll("[data-rule-demo]").forEach((card) => {
  const plan = memberPlan({quota_points_used: Number(card.dataset.ruleDemo)}, 25, 25, 4.5, 2.5, 78);
  card.dataset.memberStatus = plan.state;
  card.querySelector("[data-rule-track]").append(memberTrack(plan, 27.4));
});
guide.querySelectorAll("input[type=range]").forEach((input) => input.addEventListener("input", updateSimulator));
updateSimulator();

const tabs = Array.from(guide.querySelectorAll("[role=tab]"));
function activateTab(selected, focus) {
  for (const tab of tabs) {
    const active = tab === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    get(tab.getAttribute("aria-controls")).hidden = !active;
  }
  selected.closest(".cqm-step").querySelector("[role=status]").textContent = "";
  if (focus) selected.focus();
}
activateTab(tabs[0], false);
get("setup-tabs").hidden = false;
tabs.forEach((tab, index) => {
  tab.addEventListener("click", () => activateTab(tab, false));
  tab.addEventListener("keydown", (event) => {
    let next;
    if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault();
    activateTab(tabs[next], true);
  });
});

guide.querySelectorAll("[data-copy]").forEach((button) => {
  button.addEventListener("click", async () => {
    const target = button.dataset.copy ? get(button.dataset.copy) : button.closest(".cqm-codebox").querySelector("code");
    const status = button.closest(".cqm-panel").querySelector(".cqm-copy-status");
    try {
      await navigator.clipboard.writeText(target.textContent);
      status.textContent = "已复制";
    } catch {
      const selection = window.getSelection();
      if (selection) {
        const range = document.createRange();
        range.selectNodeContents(target);
        selection.removeAllRanges();
        selection.addRange(range);
        status.textContent = "已选中文字，可使用系统复制快捷键";
      }
    }
  });
});
"""


def _codeblock(command: str) -> str:
    return (
        '<div class="cqm-codebox">'
        f'<pre><code class="cqm-code">{escape(command)}</code></pre>'
        '<button type="button" class="cqm-copy" data-copy>复制命令</button></div>'
    )


def _tab(key: str, content: str) -> str:
    label = {"windows": "Windows", "macos": "macOS", "linux": "Linux", "cli": "高级 CLI"}[key]
    return f'<div id="guide-{key}" role="tabpanel" aria-labelledby="tab-{key}" tabindex="0"><h4>{label}</h4>{content}</div>'


def _installation_tabs() -> str:
    windows_launch = r".\installers\setup-windows.bat"
    windows = f"""
    <p>在解压好的工具目录中双击 <code class="cqm-code">installers\\setup-windows.bat</code>。</p>
    {_codeblock(windows_launch)}
    <ol>
      <li>输入你的中文成员名，例如「林工-Win台式机」。另一台 Windows 请用不同的名字。</li>
      <li>同步方式按回车选默认的远程汇总，然后粘贴 <code class="cqm-code">{_DASHBOARD_URL}</code>。</li>
      <li>输入管理员私发的团队口令，最后按回车使用默认 15 分钟间隔。</li>
    </ol>
    <p>安装器会先尝试上传一次，成功后创建当前用户的后台计划任务。只停止定时采集时运行以下命令。</p>
    {_codeblock(_UNINSTALL_WINDOWS)}"""

    def unix(scheduler: str) -> str:
        return f"""
    <p>在终端进入解压好的工具目录并运行以下命令。</p>
    {_codeblock('bash installers/setup-macos-linux.sh')}
    <ol>
      <li>输入你的独立中文成员名，按回车选择远程汇总。</li>
      <li>粘贴 <code class="cqm-code">{_DASHBOARD_URL}</code>，输入管理员私发的口令。</li>
      <li>按回车使用默认 15 分钟间隔。首次上报通过后，安装器会用 <code class="cqm-code">{scheduler}</code> 注册定时任务。</li>
    </ol>
    <p>口令保存在本机 <code class="cqm-code">~/.codex-quota-monitor/config.json</code>，文件权限为 <code class="cqm-code">0600</code>。只停止定时采集时运行以下命令。</p>
    {_codeblock(_UNINSTALL_UNIX)}"""

    cli = """<p>以下命令从项目根目录运行。Windows 如使用 Python 启动器，可将 <code class="cqm-code">python3</code> 换成 <code class="cqm-code">py -3</code>。</p>"""
    cli += "<h4>本地核查快照</h4>" + _codeblock(
        'python3 codex_quota_monitor.py collect --member-name "林工-Win台式机" --stdout'
    )
    cli += "<h4>共享目录模式</h4><p>将示例路径换为团队的同步目录。每台设备用自己的独立成员名采集，汇总侧可以生成群简报和离线看板。</p>"
    cli += _codeblock(
        'python3 codex_quota_monitor.py collect --member-name "陈工-Win工作站" --sync-dir "./quota-sync"\n'
        'python3 codex_quota_monitor.py report --brief --member-limit 25 --sync-dir "./quota-sync"\n'
        'python3 codex_quota_monitor.py dashboard --member-limit 25 --sync-dir "./quota-sync" --output dashboard.html'
    )
    return "".join((_tab("windows", windows), _tab("macos", unix("launchd")),
                    _tab("linux", unix("crontab")), _tab("cli", cli)))


def _faq() -> str:
    arrow = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>'
    entries = [
        ("如何修改我的中文显示名？",
         '<p>修改本机 <code class="cqm-code">~/.codex-quota-monitor/config.json</code> 的 '
         '<code class="cqm-code">member_name</code>。通知管理员清理旧显示名对应的记录，'
         '也可以请管理员通过云端成员映射统一显示。配置文件里有上传口令，请勿转发。</p>'),
        ("Windows 后台每 15 分钟上报会弹黑框或卡电脑吗？",
         '<p>定时任务优先使用 <code class="cqm-code">pythonw.exe</code>，不可用时改用隐藏窗口运行。'
         '用 500 条合成日志测得本地采集低于 0.2 秒。实际耗时取决于日志量、磁盘和网络。</p>'),
        ("为什么每周刚重置的前 12 小时没有预计周末用量？",
         '<p>开周前几小时样本太少，外推容易抖动。周窗口满 12 小时后，对已有当前周用量的成员自动开启预测。</p>'),
        ("我的对话内容和代码会被上传吗？",
         '<p>采集器按字段白名单解析，只上报用量数字、模型、时间和必要标识。'
         '可用 <code class="cqm-code">python3 codex_quota_monitor.py collect --stdout</code> 在本地检查将生成的快照；'
         '这条命令不需要上传口令。Windows 可将 <code class="cqm-code">python3</code> 换成 <code class="cqm-code">py -3</code>。</p>'),
        ("如何彻底卸载？",
         '<p>在工具目录运行对应命令，停止定时采集并删除本机配置。已上传记录仍按云端保留规则处理。</p>'
         + _codeblock(_UNINSTALL_WINDOWS + " -RemoveConfig")
         + _codeblock(_UNINSTALL_UNIX + ' && rm -f -- "$HOME/.codex-quota-monitor/config.json"')
         + '<p class="cqm-copy-status" role="status"></p>'),
    ]
    return "".join(
        f'<details class="cqm-panel"><summary>{escape(question)}{arrow}</summary>{answer}</details>'
        for question, answer in entries
    )


def _project(record: dict | None, fields: str) -> dict:
    record = record or {}
    return {key: record[key] for key in fields.split() if key in record}


_PREVIEW_COLORS = ("#3b82f6", "#8b5cf6", "#06b6d4", "#ec4899", "#4f46e5", "#0d9488")
_PREVIEW_HEAT = ((0.0, "#10b981"), (0.28, "#10b981"), (0.43, "#06b6d4"),
                 (0.62, "#eab308"), (0.72, "#f59e0b"), (0.86, "#f97316"), (1.0, "#dc2626"))
_PREVIEW_STATES = {"ok": "安全", "pace": "节奏预警", "approaching": "逼近红线", "exceeded": "超限", "unknown": "待同步"}


def _number(record: dict, field: str) -> float | None:
    value = record.get(field)
    return float(value) if type(value) in (int, float) and isfinite(value) else None


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}%"


def _money(value: float | None) -> str:
    if value is None:
        return "—"
    rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return "$" + format(rounded, ".2f")


def _member_name(row: dict) -> str:
    return str(row.get("member_name") or row.get("display_name") or row.get("id") or "未命名成员")


def _member_state(row: dict, used: float | None, limit: float, projected: float | None) -> str:
    if used is None:
        return "unknown"
    declared = row.get("limit_status")
    if declared in ("exceeded", "approaching"):
        return declared
    if declared != "ok":
        if used >= limit:
            return "exceeded"
        if used >= 0.8 * limit:
            return "approaching"
    projected_warning = row.get("will_exceed_at_current_pace")
    if projected_warning is None:
        projected_warning = projected is not None and projected >= limit
    return "pace" if projected_warning else "ok"


def _preview_gradient(used: float, limit: float) -> str:
    ratio = used / max(limit, 1)
    if ratio >= 1:
        return "linear-gradient(90deg,#f97316,#dc2626 50%,#b91c1c)"
    if ratio <= 0:
        return "#10b981"
    ramp = []
    for (start, start_color), (end, end_color) in zip(_PREVIEW_HEAT, _PREVIEW_HEAT[1:]):
        ramp.append(f"{start_color} {100 * start / ratio:.2f}%")
        if ratio <= end:
            t = (ratio - start) / (end - start)
            stops = [
                round(int(start_color[i:i + 2], 16) * (1 - t) + int(end_color[i:i + 2], 16) * t)
                for i in (1, 3, 5)
            ]
            ramp.append("rgb(%d,%d,%d)" % tuple(stops))
            break
    return "linear-gradient(90deg," + ",".join(ramp) + ")"


def _preview_track(used: float | None, limit: float, max_used: float) -> str:
    maximum = max(35, 1.4 * limit, max_used + 4)
    width = min(100, max(0, (used or 0) / maximum * 100))
    gradient = _preview_gradient(used or 0, limit)
    return f"""
    <div class="cqm-member-track" role="img" aria-label="{_percent(used)} 已用，{limit:g}% 红线"
         style="--cqm-red-position:{limit / maximum * 100:.4f}%">
      <div class="cqm-member-rail"><div class="cqm-member-fill" style="width:{width:.4f}%;background:{gradient}"></div></div>
      <span class="cqm-red-marker" aria-hidden="true"></span><span class="cqm-red-label">{limit:g}% 红线</span>
      <div class="cqm-preview-scale" aria-hidden="true"><span>0%</span><span>{limit:g}%</span><span>{maximum:.1f}%</span></div>
    </div>"""


def _preview_member(row: dict, used: float | None, limit: float, state: str, projected: float | None,
                    remaining_days: float | None, max_used: float) -> str:
    name = _member_name(row)
    initial = next((character.upper() for character in name if character.isalnum()), "·")
    platform = row.get("os") or ""
    platform = "macOS" if platform == "Darwin" else platform
    difference = limit - used if used is not None else None
    badge = _PREVIEW_STATES[state]
    if state == "exceeded" and difference is not None:
        badge += f" +{max(0, -difference):.1f}%"
    estimate = "等待用量" if difference is None else (
        f"超额 {max(0, -difference):.1f}%" if state == "exceeded" else f"剩 {max(0, difference):.1f}%"
    )
    budget = _number(row, "daily_budget_to_limit")
    if budget is None and difference is not None and remaining_days is not None and remaining_days > 0:
        budget = max(0, difference) / remaining_days
    metadata = []
    if budget is not None and state != "exceeded":
        metadata.append(f"<span>日均可用 {budget:.2f}%/天</span>")
    if projected is not None and (state == "pace" or row.get("will_exceed_at_current_pace")):
        metadata.append(f'<span class="cqm-preview-pace">按当前节奏预计达 {_percent(projected)}</span>')
    metadata.append(f'<span>等价成本 {_money(_number(row, "weighted_cost_usd"))}</span>')
    metadata.append(f'<span>占已用池 {_percent(_number(row, "share_of_used_percent"))}</span>')
    sessions = _number(row, "sessions_counted")
    if sessions is not None:
        metadata.append(f"<span>{sessions:g} 个会话</span>")
    age = _number(row, "stale_hours_ago")
    if row.get("is_stale") or row.get("stale") or (age is not None and age > 24):
        metadata.append(f"<span>未同步 {age:.1f}h</span>" if age is not None else "<span>未同步</span>")
    elif row.get("window_aligned") is False:
        metadata.append("<span>跨周快照</span>")
    else:
        metadata.append("<span>刚刚同步</span>" if age is not None and age < 1 / 6 else "<span>已同步</span>")
    os_badge = f'<span class="cqm-badge cqm-preview-os">{escape(str(platform))}</span>' if platform else ""
    return f"""
    <article class="cqm-preview-member" data-member-status="{state}">
      <header class="cqm-preview-identity">
        <span class="cqm-preview-avatar" aria-hidden="true">{escape(initial)}</span>
        <div class="cqm-preview-metrics">
          <h5>{escape(name)}</h5>{os_badge}<span class="cqm-badge cqm-member-badge" data-member-status="{state}">{badge}</span>
        </div>
      </header>
      <p class="cqm-preview-value"><strong>{_percent(used)}</strong><small>/ {limit:g}% 红线</small><br>{estimate}</p>
      {_preview_track(used, limit, max_used)}
      <p class="cqm-preview-meta">{"".join(metadata)}</p>
    </article>"""


def _preview_breakdown(parts: list[tuple[str, float, str]], used: float | None) -> str:
    total = sum(value for _, value, _ in parts)
    charts, legend = [], []
    progress = 0.0
    for name, value, color in parts:
        if value <= 0:
            continue
        portion = value / total * 100
        length = max(0, portion - (1.8 if 4 < portion < 99.5 else 0))
        charts.append(
            f'<circle cx="50" cy="50" r="38" pathLength="100" stroke="{color}" '
            f'stroke-linecap="round" stroke-dasharray="{length:.3f} {100 - length:.3f}" '
            f'stroke-dashoffset="{-progress:.3f}" transform="rotate(-90 50 50)"/>'
        )
        legend.append(f'<li><span class="cqm-preview-dot" style="background:{color}"></span>'
                      f'{escape(name)}<strong>{portion:.2f}%</strong></li>')
        progress += portion
    return f"""
    <section class="cqm-panel">
      <h4 id="preview-donut-title">已用周额度归因</h4>
      <div class="cqm-preview-breakdown">
        <svg viewBox="0 0 100 100" role="img" aria-labelledby="preview-donut-title">
          <g fill="none" stroke-width="7"><circle cx="50" cy="50" r="38" stroke="var(--cqm-remaining)"/>
            {"".join(charts)}
          </g>
          <text class="cqm-preview-donut-total" x="50" y="53" text-anchor="middle">{_percent(used)}</text>
          <text class="cqm-preview-donut-label" x="50" y="63" text-anchor="middle">账号周额度已用</text>
        </svg>
        <ul class="cqm-preview-legend">{"".join(legend) or "<li>暂无可归因的数据</li>"}</ul>
      </div>
    </section>"""


def _preview_table(title: str, headings: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    header = "".join(f'<th scope="col">{heading}</th>' for heading in headings)
    body = "".join("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headings)}">暂无数据</td></tr>'
    return (
        f'<details class="cqm-panel cqm-preview-drawer"><summary>{title}</summary>'
        f'<div class="cqm-scroll" tabindex="0" aria-label="{title}数据"><table class="cqm-preview-table">'
        f'<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div></details>'
    )


def _preview_dashboard(summary: dict) -> str:
    """Render the offline reference as native markup, including with scripts disabled."""
    account = summary.get("account") or {}
    window = summary.get("window") or {}
    calibration = summary.get("calibration") or {}
    used = _number(account, "secondary_used_percent")
    residual = _number(account, "residual_quota_points")
    limit = _number(account, "member_limit_percent") or 25.0
    remaining_days = _number(window, "remaining_days")
    elapsed_days = _number(window, "elapsed_days")
    window_start = _number(window, "start_epoch")
    members = sorted(summary.get("devices") or [], key=lambda row: _number(row, "quota_points_used") or 0, reverse=True)
    max_used = max((_number(row, "quota_points_used") or 0 for row in members), default=0)
    member_cards, parts = [], []
    counts = dict.fromkeys(_PREVIEW_STATES, 0)
    for index, row in enumerate(members):
        quota = _number(row, "quota_points_used")
        member_limit = _number(row, "member_limit_percent") or limit
        projected = _number(row, "projected_quota_points")
        if "projected_quota_points" not in row and quota is not None and elapsed_days and elapsed_days >= 0.5:
            projected = min(100, quota * 7 / elapsed_days)
        state = _member_state(row, quota, member_limit, projected)
        counts[state] += 1
        member_cards.append(_preview_member(row, quota, member_limit, state, projected, remaining_days, max_used))
        parts.append((_member_name(row), max(0, quota or 0), _PREVIEW_COLORS[index % len(_PREVIEW_COLORS)]))
    if residual is not None:
        parts.append(("未统计端残差（Web / App）", max(0, residual), "#f59e0b"))
    unexplained = (used or 0) - sum(value for _, value, _ in parts)
    if unexplained > 0.05:
        parts.append(("暂未归因", unexplained, "#94a3b8"))
    segment_total = sum(value for _, value, _ in parts)
    segment_scale = min(1, max(0, used or 0) / segment_total) if segment_total else 0
    bar = "".join(
        f'<span style="width:{value * segment_scale:.4f}%;background:{color}"></span>'
        for _, value, color in parts if value > 0
    )
    coefficient = _number(calibration, "usd_per_percent")
    calibration_label = "待校准"
    if coefficient is not None and coefficient > 0:
        calibration_label = ("手动校准" if calibration.get("manual_override") else "已校准") + " · $%g / 1%%" % coefficient
    seconds = _number(window, "seconds_remaining")
    if seconds is None and remaining_days is not None:
        seconds = remaining_days * 86400
    countdown = "重置时间未提供"
    if seconds is not None:
        days, remainder = divmod(max(0, int(seconds)), 86400)
        countdown = f"距重置 {days} 天 {remainder // 3600} 小时 {remainder % 3600 // 60} 分"
    health_state = next((state for state in ("exceeded", "approaching", "pace", "ok") if counts[state]), "unknown")
    health = f"{counts['exceeded']} 超限 · {counts['approaching']} 逼近"
    if health_state in ("ok", "unknown"):
        health = "全员安全" if health_state == "ok" and not counts["unknown"] else "等待成员用量"
    elif health_state == "pace":
        health = f"{counts['pace']} 节奏预警"

    levels = {"critical": "严重", "warning": "预警", "info": "提示"}
    alerts = []
    for item in summary.get("alerts") or []:
        level = str(item.get("level", "info"))
        if level not in levels:
            level = "info"
        message = str(item.get("message") or "额度提醒")
        if item.get("code") == "MODEL_PRICE_FALLBACK":
            message = "有模型使用回退价格，可在下方展开查看模型消耗与缓存明细。"
        alerts.append(f'<li data-level="{level}"><strong>{levels[level]}</strong>{escape(message)}</li>')
    source = "示例数据" if summary.get("is_demo") else "离线汇总快照"
    plan_type = str(account.get("plan_type") or "").upper()
    metadata = " · ".join(part for part in (source, plan_type) if part)

    models = []
    for model in summary.get("models") or []:
        name = str(model.get("model") or "未标注")
        if model.get("is_fallback"):
            name += "（回退价格）"
        cached = _number(model, "cached_input_tokens") or 0
        inputs = cached + (_number(model, "uncached_input_tokens") or 0)
        models.append((name, _money(_number(model, "weighted_cost_usd")), _percent(_number(model, "share_of_cost_percent")),
                       _percent(cached / inputs * 100) if inputs else "—"))
    timeline = []
    for slot in summary.get("timeline") or []:
        epoch = _number(slot, "bucket_epoch")
        offset = (epoch - window_start) / 3600 if epoch is not None and window_start is not None else None
        timeline.append((f"周窗口第 {offset:g} 小时" if offset is not None else f"时段 {len(timeline) + 1}",
                         _money(_number(slot, "total_cost_usd")), _percent(_number(slot, "secondary_used_percent"))))
    return f"""
    <div id="preview-dashboard" class="cqm-preview cqm-number" aria-label="成员周额度看板参考样例">
      <header class="cqm-preview-header">
        <div class="cqm-brand"><span class="cqm-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18h16M6 14l4-5 4 3 4-7"/><path d="M15 5h3v3"/></svg></span>
        <div><h3>Codex 成员周额度监控</h3><p>{escape(metadata)}</p></div></div>
        <a href="#redline" class="cqm-inline-link">试调成员红线</a>
      </header>
      <div class="cqm-preview-kpis">
        <section class="cqm-panel cqm-preview-kpi"><h4>全账号本周已用</h4><strong>{_percent(used)}</strong>
          <div class="cqm-bar" aria-hidden="true">{bar}</div><p>{countdown} · 本周进度 {_percent(_number(window, "progress_percent"))}</p></section>
        <section class="cqm-panel cqm-preview-kpi"><h4>红线健康度</h4><strong class="cqm-preview-health" data-member-status="{health_state}">{health}</strong>
          <p>共 {len(members)} 位成员 · {counts["pace"]} 节奏预警</p></section>
        <section class="cqm-panel cqm-preview-kpi"><h4>单成员警戒红线</h4><strong>{limit:g}%</strong><p>占账号总周额度</p></section>
        <section class="cqm-panel cqm-preview-kpi"><h4>未统计端残差（Web / App）</h4><strong>{_percent(residual)}</strong>
          <span class="cqm-badge cqm-meta-pill">{calibration_label}</span><p>占已用 {_percent(_number(account, "residual_share_of_used_percent"))}</p></section>
      </div>
      {_preview_trend_panel(limit).strip()}
      {_DASHBOARD_ACTIVITY_BODY.strip()}
      <section class="cqm-panel cqm-preview-group"><h4>各成员周额度消耗监控（{limit:g}% 警告红线）</h4>
        <div id="preview-members" class="cqm-preview-rows">{"".join(member_cards) or "<p>暂无成员用量。</p>"}</div>
      </section>
      <div class="cqm-preview-secondary">
        {_preview_breakdown(parts, used)}
        <section class="cqm-panel"><h4>告警与校准动态</h4><ul class="cqm-preview-alerts">{"".join(alerts) or "<li>当前没有额度预警。</li>"}</ul>
          <p class="cqm-preview-calibration">{escape(str(calibration.get("note") or calibration_label))}</p></section>
      </div>
      {_preview_table("模型消耗与缓存明细", ("模型", "加权成本", "占成本比", "输入缓存命中率"), models)}
      {_preview_table("7 天并发趋势数据", ("时段", "等价加权成本", "官方周额度"), timeline)}
    </div>
    """


def _preview_chart_data(summary: dict) -> dict:
    """Expose only the display fields needed by the trend and heatmap."""
    timeline = []
    for bucket in summary.get("timeline") or []:
        sample = _project(bucket, "bucket_epoch bucket_iso total_cost_usd secondary_used_percent")
        costs = bucket.get("by_device") or {}
        sample["by_device"] = {key: _number(costs, key) for key in costs if _number(costs, key) is not None}
        timeline.append(sample)
    return {
        "account": _project(summary.get("account"), "member_limit_percent"),
        "window": _project(summary.get("window"), "start_epoch start_iso end_epoch end_iso"),
        "calibration": _project(summary.get("calibration"), "usd_per_percent"),
        "devices": [_project(device, "id device_id member_name display_name quota_points_used window_aligned")
                    for device in summary.get("devices") or []],
        "timeline": timeline,
    }


def render_intro_html(sample_summary: dict | None = None) -> str:
    """Render the guide and its data-driven reference dashboard in one document."""
    demo = build_demo_summary(spread_activity=True)
    summary = demo if sample_summary is None else sample_summary
    preview = _preview_dashboard(summary)
    preview = "\n".join(line.rstrip() for line in preview.strip().splitlines())
    body = (
        _INTRO_BODY.replace("__URL__", _DASHBOARD_URL)
        .replace("__PYTHON__", _codeblock("winget install Python.Python.3.12"))
        .replace("__TABS__", _installation_tabs())
        .replace("__FAQ__", _faq())
        .replace("__PREVIEW__", preview)
    )
    data = {
        "simulator": [_project(member, "member_name os weighted_cost_usd") for member in demo["devices"]],
        "previewTrend": _preview_chart_data(summary),
    }
    chart_js = (
        "{\nconst current = data.previewTrend;\nconst limitOverride = null;\n"
        + _PREVIEW_TREND_JS + _DASHBOARD_ACTIVITY_JS
        + "renderTimeline(current);\ninitActivityTooltip();\nrenderActivity(current);\n}\n"
    )
    return _html_document(
        _TITLE, body, _INTRO_CSS + _PREVIEW_TREND_CSS + _DASHBOARD_ACTIVITY_CSS,
        data, _INTRO_JS + chart_js, shared_js=_DASHBOARD_SHARED_JS,
    )


def write_intro_html(output_path: str | Path, sample_summary: dict | None = None) -> Path:
    """Write the offline team guide."""
    return _write_html(output_path, render_intro_html(sample_summary))
