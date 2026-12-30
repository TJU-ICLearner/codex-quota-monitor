"""Contract tests for the standalone dashboard and product introduction."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from codex_quota.dashboard import build_demo_summary, render_dashboard_html, write_dashboard_html
from codex_quota.intro import render_intro_html, write_intro_html


DOCS = Path(__file__).resolve().parents[1] / "docs"


class Page(HTMLParser):
    """Read the embedded payload and assets through HTML's raw-text rules."""

    def __init__(self, document):
        super().__init__()
        self.declarations = []
        self.tags = []
        self.ids = set()
        self.styles = []
        self.scripts = []
        self.visible_text = []
        self.payload = None
        self._content = None
        self.feed(document)
        self.close()

    def handle_decl(self, declaration):
        self.declarations.append(declaration)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag in ("style", "script"):
            self._content = []

    def handle_data(self, data):
        if self._content is not None:
            self._content.append(data)
        else:
            self.visible_text.append(data)

    def handle_endtag(self, tag):
        if self._content is None:
            return
        if tag == "style":
            self.styles.append("".join(self._content))
        elif tag == "script":
            self.scripts.append("".join(self._content))
            if self.scripts[-1].startswith("{"):
                self.payload = json.loads(self.scripts[-1])
        else:
            return
        self._content = None


class HtmlGeneratorsTests(unittest.TestCase):
    def assertStandalonePage(self, document):
        self.assertTrue(document.startswith("<!DOCTYPE html>"))
        self.assertTrue(document.rstrip().endswith("</html>"))
        self.assertLess(len(document.encode("utf-8")), 250_000)
        page = Page(document)
        self.assertEqual(page.declarations, ["DOCTYPE html"])
        self.assertEqual([attrs["lang"] for tag, attrs in page.tags if tag == "html"], ["zh-CN"])
        self.assertIn("cqm-data", page.ids)
        self.assertIn("svg", {tag for tag, _ in page.tags})
        self.assertEqual(len(page.scripts), 2)
        self.assertIsInstance(page.payload, dict)
        for tag, attrs in page.tags:
            with self.subTest(tag=tag, attrs=attrs):
                if tag in ("script", "img", "iframe", "video", "audio", "source", "image", "use"):
                    self.assertNotIn("src", attrs)
                    self.assertNotIn("srcset", attrs)
                if tag in ("link", "image", "use"):
                    self.assertNotIn("href", attrs)
                    self.assertNotIn("xlink:href", attrs)
        for reference in ('<script src="http', '<link href="http', "fonts.googleapis.com",
                          "cdn.jsdelivr.net", "unpkg.com"):
            self.assertNotIn(reference, document.lower())
        css = "".join(page.styles)
        self.assertNotIn("100vh", css)
        self.assertNotRegex(css, r"(?i)@import\b|url\(\s*['\"]?(?:https?:)?//")
        self.assertNotRegex(css, r"(?<![\w-])--(?:background|foreground|card|border)\s*:")
        self.assertRegex(css, r"var\(--background,")
        self.assertRegex(css, r"var\(--foreground,")
        for selector in ("html", "body", r"\.cqm-page"):
            blocks = re.findall(r"(?m)^\s*" + selector + r"\s*\{([^}]+)\}", css)
            for block in blocks:
                self.assertNotRegex(block, r"\bmax-width\s*:|margin[^;]*\bauto\b")
        return page

    def test_dashboard_is_an_offline_orca_compatible_html5_page(self):
        page = self.assertStandalonePage(render_dashboard_html())
        self.assertIsNone(page.payload["api_url"])
        self.assertEqual(page.payload["summary"], build_demo_summary(spread_activity=True))
        self.assertTrue({"file", "weekly-bar", "member-rows", "device-rows", "model-bars", "timeline"} <= page.ids)

    def assertOfflineGuide(self, document):
        self.assertLess(len(document.encode("utf-8")), 200_000)
        self.assertNotRegex(document, r"\bcqm-[0-9a-f]{6,}\b")
        self.assertNotIn("API_TOKEN", document)
        return self.assertStandalonePage(document)

    def test_intro_is_an_offline_orca_compatible_html5_page(self):
        page = self.assertOfflineGuide(render_intro_html())
        self.assertEqual(len(page.payload["simulator"]), 4)
        self.assertTrue({"sim-official", "sim-limit", "sim-k", "sim-members", "architecture-svg-title",
                         "guide-macos", "guide-linux", "guide-windows", "guide-cli"} <= page.ids)

    def test_guide_is_complete_without_neighbor_files_or_embedded_documents(self):
        document = render_intro_html()
        page = self.assertOfflineGuide(document)
        for tag, attrs in page.tags:
            self.assertNotEqual(tag, "iframe")
            self.assertNotIn("srcdoc", attrs)
            if "href" in attrs:
                link = attrs["href"]
                self.assertTrue(link.startswith(("#", "https://")), link)
                if link.startswith("#"):
                    self.assertIn(link[1:], page.ids)
            if "src" in attrs:
                self.assertTrue(attrs["src"].startswith("data:"), attrs["src"])
        for filename in ("dashboard.sample.html", "README.md", "DEPLOY.md", "intro.html"):
            self.assertNotIn(filename, document)
        self.assertTrue({"principles", "redline", "onboarding", "reference", "faq",
                         "preview-dashboard", "preview-donut-title", "preview-members"} <= page.ids)

        text = " ".join(page.visible_text)
        for copy in (
            "监控原理", "25% 红线", "模拟器", "使用规则", "系统架构图", "参考网页样例", "成员常见问题",
            "Windows", "macOS", "Linux", "setup-windows.bat", "-Uninstall -RemoveConfig",
            "setup-macos-linux.sh --uninstall", "Cloudflare Workers + KV", "5.0%", "78.0%",
            "日均可用", "按当前节奏预计达 25.5%", "告警与校准动态",
        ):
            self.assertIn(copy, text if copy != "系统架构图" else document)
        members = [attrs["data-member-status"] for tag, attrs in page.tags
                   if tag == "article" and attrs.get("class") == "cqm-preview-member"]
        self.assertEqual(members, ["exceeded", "approaching", "pace", "ok"])
        rails = [attrs["aria-label"] for tag, attrs in page.tags
                 if tag == "div" and attrs.get("class") == "cqm-member-track"]
        self.assertEqual(rails, [f"{usage} 已用，25% 红线" for usage in ("27.4%", "22.6%", "16.4%", "6.6%")])
        self.assertEqual(sum("cqm-preview-kpi" in attrs.get("class", "").split()
                             for _, attrs in page.tags), 4)
        for row in build_demo_summary()["devices"]:
            self.assertIn(row["member_name"], text)

    def test_dashboard_escapes_embedded_json_and_custom_title(self):
        payload = "</script><img src=x onerror=1>"
        summary = build_demo_summary()
        summary["devices"][0]["member_name"] = payload
        summary["devices"][0]["display_name"] = payload
        summary["alerts"][0]["message"] = "</ScRiPt><svg onload=1>&"
        document = render_dashboard_html(summary, api_url="/api/summary", title=payload)
        page = self.assertStandalonePage(document)
        self.assertNotIn("</script><img", document.lower())
        self.assertNotIn("</script><svg", document.lower())
        self.assertIn("&lt;/script&gt;&lt;img", document)
        self.assertIn(r"\u003c/script\u003e", document)
        self.assertEqual(page.payload["summary"]["devices"][0]["display_name"], payload)
        self.assertEqual(page.payload["summary"]["devices"][0]["member_name"], payload)
        self.assertEqual(page.payload["summary"]["alerts"], summary["alerts"])
        self.assertEqual(page.payload["api_url"], "/api/summary")

    def test_dashboard_with_empty_devices(self):
        summary = {
            "schema_version": "1.0", "devices": [], "models": [], "timeline": [],
            "account": {"secondary_used_percent": 0, "residual_quota_points": None},
            "calibration": {"status": "uncalibrated"},
        }
        page = self.assertStandalonePage(render_dashboard_html(summary))
        self.assertEqual(page.payload["summary"], summary)
        self.assertTrue({"no-devices", "no-models", "donut"} <= page.ids)

    def test_dashboard_with_one_uncalibrated_device(self):
        summary = build_demo_summary()
        summary["devices"] = summary["devices"][:1]
        summary["account"]["residual_quota_points"] = None
        summary["account"]["residual_share_of_used_percent"] = None
        summary["calibration"] = {"status": "uncalibrated", "usd_per_percent": None}
        page = self.assertStandalonePage(render_dashboard_html(summary))
        current = page.payload["summary"]
        self.assertEqual(len(current["devices"]), 1)
        self.assertEqual(current["calibration"]["status"], "uncalibrated")
        self.assertIsNone(current["account"]["residual_quota_points"])

    def test_dashboard_with_calibrated_devices_and_all_alert_levels(self):
        summary = build_demo_summary()
        summary["alerts"].extend([
            {"level": "warning", "code": "WARN", "message": "本周额度预警"},
            {"level": "critical", "code": "CRIT", "message": "周额度即将用尽"},
        ])
        page = self.assertStandalonePage(render_dashboard_html(summary))
        current = page.payload["summary"]
        self.assertEqual(current["calibration"]["status"], "calibrated")
        self.assertEqual([alert["level"] for alert in current["alerts"]], ["critical", "warning", "warning", "info", "warning", "critical"])
        self.assertEqual(len(current["devices"]), 4)
        self.assertTrue(any(row["is_fallback"] for row in current["models"]))
        self.assertTrue(any(len(bucket["by_device"]) > 1 for bucket in current["timeline"]))
        attributed = sum(device["quota_points_used"] for device in current["devices"])
        self.assertAlmostEqual(attributed + current["account"]["residual_quota_points"],
                               current["account"]["secondary_used_percent"], places=2)
        self.assertAlmostEqual(sum(bucket["total_cost_usd"] for bucket in current["timeline"]),
                               current["account"]["total_monitored_cost_usd"])

    def test_demo_models_four_independent_members_at_different_states(self):
        summary = build_demo_summary()
        members = summary["devices"]
        self.assertEqual([member["member_name"] for member in members], [
            "林工-Win台式机", "陈工-Win工作站", "王工-Mac主力", "周工-Win笔记本",
        ])
        self.assertEqual([member["os"] for member in members], ["Windows", "Windows", "Darwin", "Windows"])
        self.assertEqual(len({member["id"] for member in members}), 4)
        self.assertEqual([member["quota_points_used"] for member in members], [27.4, 22.6, 16.4, 6.6])
        self.assertEqual([member["limit_status"] for member in members], ["exceeded", "approaching", "ok", "ok"])
        self.assertAlmostEqual(members[1]["daily_budget_to_limit"], 0.96)
        self.assertEqual(round(members[2]["projected_quota_points"], 1), 25.5)
        self.assertTrue(members[2]["will_exceed_at_current_pace"])
        self.assertFalse(members[3]["will_exceed_at_current_pace"])
        self.assertEqual(summary["window"]["elapsed_days"], 4.5)
        self.assertEqual(summary["window"]["remaining_days"], 2.5)
        self.assertEqual(summary["account"]["secondary_used_percent"], 78.0)
        self.assertEqual(summary["account"]["residual_quota_points"], 5.0)
        self.assertTrue({
            "MEMBER_QUOTA_EXCEEDED", "MEMBER_QUOTA_NEAR_LIMIT", "MEMBER_PACE_WARNING"
        } <= {alert["code"] for alert in summary["alerts"]})

    def test_member_red_line_heat_and_broadcast_contract(self):
        document = render_dashboard_html()
        page = self.assertStandalonePage(document)
        fields = {attrs.get("id"): attrs for tag, attrs in page.tags if tag == "input"}
        self.assertEqual(fields["member-limit"]["value"], "25")
        self.assertEqual((fields["member-limit"]["min"], fields["member-limit"]["max"]), ("5", "100"))
        self.assertIn("25% 警告红线", document)
        self.assertTrue({"copy-broadcast", "broadcast-status", "broadcast-fallback"} <= page.ids)
        self.assertIn("border-left: 2px dashed", "".join(page.styles))
        script = page.scripts[-1]
        for feature in (
            "function getMemberHeat(usedPct, limitPct)", "usedPct / Math.max(1, limitPct)",
            "Math.max(35, plan.limit * 1.4, maxUsed + 4)", "data-member-red-line",
            "linear-gradient(90deg, #f97316 0%, #dc2626 50%, #b91c1c 100%)",
            "function groupBroadcast()", "navigator.clipboard.writeText(text)", "fallback.select()",
        ):
            self.assertIn(feature, script)
        for color in ("🔴", "🟠", "🟡", "🟢", "⚪"):
            self.assertIn(color, script)

    def test_dashboard_studio_layout_and_offline_controls(self):
        document = render_dashboard_html()
        page = self.assertStandalonePage(document)
        self.assertLess(len(document.encode("utf-8")), 160_000)
        self.assertIn('<div class="cqm-shell">', document)
        css = "".join(page.styles)
        self.assertRegex(css, r"\.cqm-shell\s*\{[^}]*max-width:\s*1120px;[^}]*margin-inline:\s*auto")
        self.assertIn('.cqm-page[data-cqm-theme="dark"]', css)
        self.assertIn('.cqm-page[data-cqm-theme="light"]', css)
        self.assertIn("@media (prefers-color-scheme: dark)", css)
        self.assertTrue({"theme-toggle", "decrease-limit", "increase-limit", "model-count", "timeline-count"} <= page.ids)
        self.assertIn('id="single-member-hint" class="cqm-member-hint" hidden', document)
        self.assertLess(document.index('id="copy-broadcast"'), document.index('class="cqm-kpis"'))
        self.assertLess(document.index('<footer class="cqm-footer">'), document.index('id="import-json"'))
        self.assertRegex(css, r"\.cqm-member-rail\s*\{[^}]*height:\s*14px;[^}]*border-radius:\s*999px")

    def test_dashboard_trend_has_two_modes_and_an_interactive_threshold(self):
        document = render_dashboard_html()
        page = self.assertStandalonePage(document)
        toggles = {attrs["data-trend-mode"]: attrs for tag, attrs in page.tags
                   if tag == "button" and "data-trend-mode" in attrs}
        self.assertEqual({mode: attrs["aria-pressed"] for mode, attrs in toggles.items()},
                         {"cumulative": "true", "hourly": "false"})
        self.assertTrue(all(attrs["aria-controls"] == "timeline" for attrs in toggles.values()))
        self.assertTrue({"timeline", "timeline-legend", "trend-description"} <= page.ids)
        for text in ("累计周额度曲线", "分时并发曲线", "成员红线", "暂无 7 天分时趋势样本"):
            self.assertIn(text, document)
        script = page.scripts[-1]
        for contract in (
            "function monotonePath(points)", "Math.hypot(tangent[i] / slope, tangent[i + 1] / slope)",
            'path += " C "',
            'svg("linearGradient"', 'data-trend-area', '"stop-opacity": 0.08',
            'data-trend-threshold', 'data-trend-limit-label', 'data-trend-crosshair',
            'addEventListener("pointermove"', 'addEventListener("pointerdown"', 'ArrowLeft',
            "Math.max(30, limit * 1.25, maxValue * 1.1)", "running / sum * member.quota",
            "if (member.quota !== null && i === hourly.length - 1) return member.quota",
            "if (cumulative && data.length === 1 && origin === null) origin = first - 3600000",
        ):
            self.assertIn(contract, script)
        self.assertRegex(script, r"function applyLimit\(\)[^}]+renderTimeline\(current\)")
        self.assertNotIn("堆叠柱", document)

    @unittest.skipUnless(shutil.which("node"), "Node is optional for executing the inline JavaScript")
    def test_trend_spline_preserves_sampled_extrema_and_exact_member_endpoints(self):
        page = Page(render_dashboard_html())
        script = page.scripts[-1]
        functions = (
            script[script.index("const get ="):script.index("function quotaParts")]
            + script[script.index("const stamp ="):script.index("const dateFormat =")]
            + script[script.index("function monotonePath"):script.index("function trendMeasure")]
        )
        checks = """
const samples = [[0, 0], [3, 10], [11, 10], [11.01, 3], [19, 0], [20, 12]];
const coordinates = monotonePath(samples).trim().split(/\\s+/);
let checked = 0;
for (let i = 0; i < samples.length - 1; i++) {
  const start = samples[i][1], end = samples[i + 1][1];
  const offset = 3 + i * 7;
  if (coordinates[offset] !== "C") throw Error("Expected a cubic segment");
  const y1 = Number(coordinates[offset + 2]), y2 = Number(coordinates[offset + 4]);
  for (let sample = 0; sample <= 64; sample++) {
    const t = sample / 64, d = 1 - t;
    const y = d ** 3 * start + 3 * d * d * t * y1 + 3 * d * t * t * y2 + t ** 3 * end;
    if (y < Math.min(start, end) - 1e-8 || y > Math.max(start, end) + 1e-8) throw Error("Spline overshoot");
    checked++;
  }
}
const full = buildTrendData(demo);
const partial = buildTrendData({
  devices: [{id:"no-hours", quota_points_used:7}, {id:"cost-only"}],
  calibration: {usd_per_percent:0.625},
  timeline: [
    {bucket_epoch:1, by_device:{"cost-only":0.625}}, {bucket_epoch:3601, by_device:{"cost-only":0.625}}
  ]
});
console.log(JSON.stringify({
  checked, endpoints: full.lines.map(line => line.cumulative.at(-1)),
  partial: partial.lines.map(line => line.cumulative)
}));
"""
        result = subprocess.run(
            ["node"], input=functions + "const demo = " + json.dumps(build_demo_summary()) + ";\n" + checks,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "checked": 325,
            "endpoints": [27.4, 22.6, 16.4, 6.6],
            "partial": [[None, 7], [1, 2]],
        })

    def test_activity_heatmap_is_standalone_and_follows_the_dashboard_theme(self):
        document = render_dashboard_html()
        page = self.assertStandalonePage(document)
        css = "".join(page.styles)
        light = ("rgba(15, 23, 42, 0.065)", "#bbf7d0", "#4ade80", "#16a34a", "#14532d")
        dark = ("rgba(255, 255, 255, 0.06)", "#115e59", "#b45309", "#ea580c", "#ef4444")
        for selector, colors in ((r"\.cqm-page", light), (r'\.cqm-page\[data-cqm-theme="dark"\]', dark),
                                 (r'\.cqm-page:not\(\[data-cqm-theme="light"\]\)', dark)):
            blocks = re.findall(selector + r"\s*\{([^}]+)\}", css)
            for level, color in enumerate(colors):
                self.assertTrue(any(f"--cqm-heat-{level}: {color}" in block for block in blocks))
                self.assertIn(f'[data-heat-level="{level}"] {{ background: var(--cqm-heat-{level}); }}', css)
        self.assertIn('@media (prefers-color-scheme: dark) {\n  .cqm-page:not([data-cqm-theme="light"])', css)
        self.assertTrue({"activity-heatmap-panel", "activity-tabs", "activity-grids", "activity-stats",
                         "activity-legend", "activity-tooltip", "activity-empty"} <= page.ids)
        tooltip = next(attrs for _, attrs in page.tags if attrs.get("id") == "activity-tooltip")
        self.assertEqual(tooltip["role"], "tooltip")
        self.assertIn("hidden", tooltip)
        self.assertLess(document.index('id="timeline-details"'), document.index('id="activity-heatmap-panel"'))
        self.assertLess(document.index('id="activity-heatmap-panel"'), document.index('class="cqm-overview"'))
        self.assertIn("本周暂无分时活跃数据", page.visible_text)
        script = page.scripts[-1]
        for text in ("本周活跃热力图（7 天 × 24 小时）", "分成员卡片", "全员汇总", "活跃天数", "活跃小时", "重度时段", "峰值时段", "并发成员：",
                     "pointerenter", "ArrowRight", 'button.dataset.heatLevel', '"aria-pressed"', "活动强度图例"):
            self.assertIn(text, document)
        self.assertRegex(script, r"renderTimeline\(summary\);\s*renderActivity\(summary\);")
        self.assertIn('const activityTicks = [0, 4, 8, 12, 16, 20, 23]', script)
        self.assertIn('hour + ":00–" + hour + ":59"', script)

    def test_activity_layout_uses_squares_and_defaults_to_member_cards(self):
        page = Page(render_dashboard_html())
        css = "".join(page.styles)
        cell = re.search(r"\.cqm-activity-cell\s*\{([^}]+)\}", css).group(1)
        for rule in ("aspect-ratio: 1 / 1", "width: 100%", "border-radius: 3.5px"):
            self.assertIn(rule, cell)
        self.assertNotRegex(cell, r"\bheight\s*:")
        self.assertIn("44px repeat(24, minmax(8px, 15px)) 40px", css)
        self.assertIn('62px repeat(24, minmax(11px, 21px)) 46px', css)
        self.assertIn('@media (min-width: 900px) {\n  [data-view="cards"]', css)
        self.assertIn('grid-template-columns: repeat(2, minmax(0, 1fr))', css)
        self.assertIn('.cqm-activity-layout[data-view="wide"]', css)
        self.assertIn('grid-template-columns: minmax(0, max-content) minmax(148px, 1fr)', css)
        toggle = {attrs["data-activity-view"]: attrs["aria-pressed"] for tag, attrs in page.tags
                  if tag == "button" and "data-activity-view" in attrs}
        self.assertEqual(toggle, {"cards": "true", "all": "false"})
        self.assertIn('let activitySelection = "cards"', page.scripts[-1])
        self.assertIn('show(multiple ? activitySelection : "single")', page.scripts[-1])

    @unittest.skipUnless(shutil.which("node"), "Node is optional for executing the inline JavaScript")
    def test_activity_bins_all_days_and_scales_each_member_to_weekly_points(self):
        script = Page(render_dashboard_html()).scripts[-1]
        functions = (
            script[script.index("const get ="):script.index("function quotaParts")]
            + script[script.index("const stamp ="):script.index("const dateFormat =")]
            + script[script.index("const activityLevels"):script.index("function activitySwatch")]
            + script[script.index("function activityDailyTotals"):script.index("function renderActivityGrid")]
        )
        checks = """
const local = (day, hour) => new Date(2027, 2, day, hour).valueOf() / 1000;
const sample = (day, hour, by_device) => ({bucket_epoch: local(day, hour), by_device});
const summary = {
  window: {start_epoch: local(12, 2), end_epoch: local(19, 2)},
  calibration: {usd_per_percent: 0.5},
  devices: [{id:"a", device_id:"alias", member_name:"甲", quota_points_used:10}, {device_id:"b"}],
  timeline: [sample(11, 23, {a:99}), sample(12, 2, {a:1}), sample(12, 3, {a:2, alias:9, b:0.5}),
    sample(12, 5, {alias:1}), sample(14, 15, {b:1}), sample(19, 1, {alias:1}), sample(19, 2, {a:99})],
};
const heat = buildActivityData(summary);
const fallback = buildActivityData({...summary, window:{}, calibration:{}, timeline:[sample(14, 15, {b:1})]});
const demoHeat = buildActivityData({...demo, devices: [...demo.devices].reverse()});
const rowTotals = ({cells}) => Array.from({length:7}, (_, i) =>
  cells.slice(i * 24, i * 24 + 24).reduce((sum, cell) => sum + cell.quotaPoints, 0));
const weekTotals = ({members}) => members.map((member) => Number(rowTotals(member).reduce((a, b) => a + b).toFixed(4)));
const rounding = Array.from({length: 168}, (_, i) => ({quotaPoints: i % 24 === 0 ? 0.24 : 0}));
console.log(JSON.stringify({
  days: heat.days.map((day) => day.key), lengths: heat.members.map(({cells}) => cells.length),
  slots: heat.all.cells.flatMap((cell, idx) => cell.costUsd ? [[idx, cell.costUsd, cell.quotaPoints, cell.activeMembers]] : []),
  totals: weekTotals(heat), reference: weekTotals(demoHeat),
  everyMemberHasLightSlot: demoHeat.members.every(({cells}) => cells.some((cell) => heatLevel(cell.quotaPoints, cell.costUsd) === 1)),
  fallback: [fallback.days[0].key, fallback.days[6].key, fallback.members[1].cells[159].quotaPoints],
  fallbackDays: activityDailyTotals(fallback.members[1].cells),
  rounding: activityDailyTotals(rounding),
  empty: buildActivityData({...summary, timeline: []}),
  quotaLevels: [0.1, 0.499, 0.5, 1.499, 1.5, 2.999, 3].map((value) => heatLevel(value, 5)),
  costLevels: [0, 0.29, 0.30, 0.89, 0.90, 1.79, 1.80].map((value) => heatLevel(null, value)),
}));
"""
        result = subprocess.run(
            ["node"], input=functions + "const demo = " + json.dumps(build_demo_summary(spread_activity=True)) + ";\n" + checks,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "days": [f"2027-03-{day}" for day in range(12, 19)], "lengths": [168, 168],
            "slots": [[2, 1, 2, ["甲"]], [3, 2.5, 5, ["甲", "b"]], [5, 1, 2, ["甲"]],
                      [63, 1, 2, ["b"]], [145, 1, 2, ["甲"]]],
            "totals": [10, 3], "reference": [27.4, 22.6, 16.4, 6.6],
            "everyMemberHasLightSlot": True,
            "fallback": ["2027-03-08", "2027-03-14", None], "empty": None,
            "fallbackDays": [0, 0, 0, 0, 0, 0, None],
            "rounding": [0.3, 0.3, 0.3, 0.2, 0.2, 0.2, 0.2],
            "quotaLevels": [1, 1, 2, 2, 3, 3, 4], "costLevels": [0, 1, 2, 2, 3, 3, 4],
        })

    def test_secondary_details_start_closed(self):
        document = render_dashboard_html()
        page = Page(document)
        details = [attrs for tag, attrs in page.tags if tag == "details"]
        self.assertEqual([attrs["id"] for attrs in details], ["model-details", "calibration-details"])
        self.assertTrue(all("open" not in attrs for attrs in details))
        trend = next(attrs for tag, attrs in page.tags if tag == "section" and attrs.get("id") == "timeline-details")
        self.assertNotIn("hidden", trend)
        self.assertLess(document.index('class="cqm-panel cqm-members"'), document.index('id="timeline-details"'))
        self.assertLess(document.index('id="timeline-details"'), document.index('class="cqm-overview"'))
        self.assertLess(document.index('id="timeline-details"'), document.index("<details"))
        self.assertNotIn('if (!get("timeline-details").open) return;', page.scripts[-1])

    def test_history_and_member_admin_require_a_live_api(self):
        for api_url in (None, "/api/summary"):
            with self.subTest(api_url=api_url):
                page = self.assertStandalonePage(render_dashboard_html(api_url=api_url))
                elements = {attrs["id"]: (tag, attrs) for tag, attrs in page.tags if "id" in attrs}
                for name, tag in (("history-week-select", "select"), ("open-member-admin", "button"),
                                  ("member-admin-modal", "dialog"), ("history-banner", "div")):
                    self.assertEqual(elements[name][0], tag)
                    self.assertIn("hidden", elements[name][1])
                self.assertEqual(elements["history-week-select"][1]["aria-label"], "切换统计周期")
                self.assertIn(("option", {"value": ""}), page.tags)
                default = elements["member-admin-default-limit"][1]
                self.assertEqual((default["min"], default["max"], default["step"]), ("1", "100", "1"))
                self.assertEqual(page.payload["api_url"], api_url)
                script = page.scripts[-1]
                live = script[script.index("if (payload.api_url) {"):]
                self.assertIn('historyWeek.hidden = false', live)
                self.assertIn('get("open-member-admin").hidden = false', live)
                self.assertIn('else loadHistory()', live)
                self.assertIn('if (payload.auto_refresh) refresh("", true)', live)
                for contract in (
                    'credentials: "same-origin"', 'response.status === 401',
                    'endpoint.searchParams.set("week", week)', 'method: "PUT"', 'method: "DELETE"',
                    'include_current_history=1&prune_config=1', 'button.textContent = "确认删除？"',
                    'historyWeek.value = shownWeek',
                ):
                    self.assertIn(contract, script)

    def test_intro_teaches_member_commands_and_has_red_line_simulator(self):
        document = render_intro_html()
        page = self.assertOfflineGuide(document)
        self.assertIn("一台设备对应一名成员", document)
        self.assertIn("一键复制群播报", document)
        self.assertIn("report --brief --member-limit 25", document)
        self.assertIn("--member-name &quot;林工-Win台式机&quot;", document)
        self.assertIn("--member-name &quot;陈工-Win工作站&quot;", document)
        self.assertIn("memberTrack(plan, maxUsed)", page.scripts[-1])
        self.assertEqual(
            [member["member_name"] for member in page.payload["simulator"]],
            [member["member_name"] for member in build_demo_summary()["devices"]],
        )

    def test_guide_reference_opens_the_live_dashboard_trend_renderer_inline(self):
        document = render_intro_html()
        page = self.assertOfflineGuide(document)
        self.assertFalse(any(tag == "iframe" or "srcdoc" in attrs for tag, attrs in page.tags))
        self.assertLess(document.index('id="preview-dashboard"'), document.index('id="timeline-details"'))
        self.assertLess(document.index('id="timeline-details"'), document.index('id="preview-members"'))
        trend = next(attrs for tag, attrs in page.tags if tag == "details" and attrs.get("id") == "timeline-details")
        self.assertIn("open", trend)
        modes = {attrs["data-trend-mode"]: attrs.get("aria-pressed") for tag, attrs in page.tags
                 if tag == "button" and "data-trend-mode" in attrs}
        self.assertEqual(modes, {"cumulative": "true", "hourly": "false"})
        for text in ("累计周额度曲线", "分时并发曲线", "25% 成员红线"):
            self.assertIn(text, document)
        script = page.scripts[-1]
        for feature in ('svg("linearGradient"', 'data-trend-threshold', 'data-trend-crosshair',
                        'addEventListener("pointermove"', 'renderTimeline(current)'):
            self.assertIn(feature, script)
        dashboard_script = Page(render_dashboard_html()).scripts[-1]
        chart_start = dashboard_script.index("function monotonePath")
        chart_end = dashboard_script.index("function renderTimeline", chart_start)
        self.assertIn(dashboard_script[chart_start:chart_end], script)
        self.assertIn("stop-opacity: .25", document)
        trend_data = page.payload["previewTrend"]
        self.assertEqual([row["quota_points_used"] for row in trend_data["devices"]], [27.4, 22.6, 16.4, 6.6])
        self.assertEqual(trend_data["account"]["member_limit_percent"], 25)
        self.assertEqual(trend_data["timeline"][-1]["secondary_used_percent"], 78)

    def test_guide_reference_reuses_the_inline_hourly_dashboard_heatmap(self):
        document = render_intro_html()
        page = self.assertOfflineGuide(document)
        self.assertFalse(any(tag == "iframe" or "srcdoc" in attrs for tag, attrs in page.tags))
        heatmap = document.index('id="activity-heatmap-panel"')
        self.assertLess(document.index('id="timeline-details"'), heatmap)
        self.assertLess(heatmap, document.index('id="preview-members"'))
        text = " ".join(page.visible_text)
        for copy in ("7 天 × 24 小时", "分成员卡片", "全员汇总"):
            self.assertIn(copy, text)
        toggle = {attrs["data-activity-view"]: attrs["aria-pressed"] for tag, attrs in page.tags
                  if tag == "button" and "data-activity-view" in attrs}
        self.assertEqual(toggle, {"cards": "true", "all": "false"})
        css = "".join(page.styles)
        for rule in ("--cqm-heat-1: #bbf7d0", "--cqm-heat-3: #ea580c", "aspect-ratio: 1 / 1"):
            self.assertIn(rule, css)
        dashboard = Page(render_dashboard_html())
        dashboard_js = dashboard.scripts[-1]
        heatmap_js = dashboard_js[dashboard_js.index("const activityLevels"):dashboard_js.index("const svgNS")].rstrip()
        self.assertIn(heatmap_js, page.scripts[-1])
        self.assertIn("initActivityTooltip();\nrenderActivity(current);", page.scripts[-1])
        preview = page.payload["previewTrend"]
        self.assertEqual(preview["timeline"], dashboard.payload["summary"]["timeline"])
        self.assertEqual(preview["window"]["end_epoch"], dashboard.payload["summary"]["window"]["end_epoch"])

    def test_guide_onboarding_sections_and_disclosure_controls(self):
        document = render_intro_html()
        page = self.assertOfflineGuide(document)
        self.assertIn("Codex 成员周额度监控 · 使用手册", document)
        self.assertIn("访问口令请向管理员获取", document)
        links = {attrs.get("href") for tag, attrs in page.tags if tag == "a"}
        self.assertTrue({"#principles", "#redline", "#onboarding", "#reference", "#faq"} <= links)
        disclosures = [attrs for tag, attrs in page.tags if tag == "details"]
        self.assertEqual(sum(attrs.get("class") == "cqm-panel" for attrs in disclosures), 5)
        self.assertTrue(all("open" not in attrs for attrs in disclosures if attrs.get("id") != "timeline-details"))
        self.assertIn(r"installers\setup-windows.bat", document)
        self.assertIn("winget install Python.Python.3.12", document)
        self.assertIn("setup-macos-linux.sh --uninstall", document)
        self.assertIn("-Uninstall -RemoveConfig", document)
        self.assertIn("0600", document)

    def test_api_only_dashboard_starts_without_sample_metrics(self):
        page = self.assertStandalonePage(render_dashboard_html(api_url="/api/summary"))
        self.assertTrue(page.payload["auto_refresh"])
        self.assertEqual(page.payload["api_url"], "/api/summary")
        self.assertEqual(page.payload["summary"], {"account": {}, "devices": []})

    def test_intro_uses_provided_summary_and_excludes_unused_metadata(self):
        summary = build_demo_summary()
        summary["is_demo"] = False
        summary["account"]["secondary_used_percent"] = 43.7
        summary["account"]["account_fingerprints"] = ["sha256:example-private"]
        summary["devices"][0]["member_name"] = "' onload='alert(1)"
        summary["devices"][1].pop("member_name")
        summary["devices"][1]["display_name"] = "</script><img src=x onerror=1>"
        summary["token"] = "cqm-" + "a1b2c3"
        summary["API_TOKEN"] = "private-token-value"
        document = render_intro_html(summary)
        page = self.assertOfflineGuide(document)
        visible = " ".join(page.visible_text)
        self.assertNotIn("sha256:example-private", document)
        self.assertNotIn(summary["token"], document)
        self.assertNotIn(summary["API_TOKEN"], document)
        self.assertNotIn("</script><img", document.lower())
        self.assertTrue(all(not any(attr.startswith("on") for attr in attrs) for _, attrs in page.tags))
        self.assertNotIn("img", [tag for tag, _ in page.tags])
        self.assertIn("离线汇总快照", visible)
        self.assertIn("43.7%", visible)
        self.assertIn(summary["devices"][0]["member_name"], visible)
        self.assertIn(summary["devices"][1]["display_name"], visible)

    def test_writers_create_utf8_html_at_the_requested_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            dashboard_path = Path(directory) / "dashboard" / "snapshot.html"
            intro_path = Path(directory) / "intro" / "index.html"
            summary = build_demo_summary()
            self.assertEqual(write_dashboard_html(str(dashboard_path), summary=summary), dashboard_path)
            self.assertEqual(write_intro_html(intro_path, sample_summary=summary), intro_path)
            self.assertEqual(dashboard_path.read_text("utf-8"), render_dashboard_html(summary))
            self.assertEqual(intro_path.read_text("utf-8"), render_intro_html(summary))

    def test_checked_in_samples_are_current_and_orca_compatible(self):
        for filename, expected in (
            ("intro.html", render_intro_html()),
            ("Codex周额度监控-成员使用指南.html", render_intro_html()),
            ("dashboard.sample.html", render_dashboard_html()),
        ):
            with self.subTest(filename=filename):
                path = DOCS / filename
                self.assertTrue(path.is_file())
                document = path.read_text(encoding="utf-8")
                self.assertStandalonePage(document)
                if filename == "dashboard.sample.html":
                    self.assertLess(path.stat().st_size, 160_000)
                else:
                    self.assertOfflineGuide(document)
                    self.assertEqual(path.read_bytes(), (DOCS / "intro.html").read_bytes())
                self.assertEqual(document, expected)


if __name__ == "__main__":
    unittest.main()
