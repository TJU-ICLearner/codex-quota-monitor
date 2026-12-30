import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import test from "node:test";
import worker from "../cloudflare/worker.js";

const ROOT = new URL("../", import.meta.url);
const ORIGIN = "https://monitor.example.test";
const TOKEN = "test+token/%123";
const AUTH = { Authorization: "Bearer " + TOKEN };
const DAY = 86400;
const START = Date.parse("2026-07-06T12:00:00Z") / 1000;
const NOW = START + 3 * DAY;
const RESET = START + 7 * DAY;
const WEEK = "2026-07-13";
const BODYSIZE = 2 * 1024 * 1024;

class MemoryKV {
  constructor({ pageSize = 2, emptyPage = false } = {}) {
    this.values = new Map();
    this.writes = new Map();
    this.listCalls = [];
    this.getCalls = [];
    this.pageSize = pageSize;
    this.emptyPage = emptyPage;
  }

  async put(key, value, options) {
    this.values.set(key, value);
    this.writes.set(key, options);
  }

  async list({ prefix, cursor }) {
    this.listCalls.push({ prefix, cursor });
    const names = [...this.values.keys()].filter(name => name.startsWith(prefix)).sort();
    const from = cursor ? Number(cursor.split(":").at(-1)) : 0;
    if (this.emptyPage && cursor === String(this.pageSize)) {
      return { keys: [], list_complete: false, cursor: "gap:" + from };
    }
    const to = from + this.pageSize;
    const keys = names.slice(from, to).map(name => ({ name }));
    return to >= names.length ? { keys, list_complete: true } : { keys, list_complete: false, cursor: String(to) };
  }

  async get(key) {
    this.getCalls.push(key);
    return this.values.get(key) ?? null;
  }

  async delete(key) {
    this.values.delete(key);
  }
}

function request(env, path, init) {
  return worker.fetch(new Request(new URL(path, ORIGIN), init), env, {});
}

function post(env, path, body, headers = {}) {
  return request(env, path, { method: "POST", body, headers });
}

function upload(env, snapshot, headers = AUTH) {
  return post(env, "/api/snapshot", JSON.stringify(snapshot), { "Content-Type": "application/json", ...headers });
}

function date(epoch) {
  return new Date(epoch * 1000).toISOString().replace(".000Z", "Z");
}

function python(code, input) {
  const result = spawnSync("python3", ["-B", "-c", code], { cwd: ROOT, input, encoding: "utf8" });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
}

function fixture() {
  const speeds = [29, 21, 16, 6];
  const ids = ["desk-win", "render-win", "shop-win", "travel-mac"];
  const laterHour = START + 12 * 3600;
  const snapshots = ids.map((id, index) => {
    const cost = speeds[index];
    const seen = NOW - (index === 0 ? 26 * 3600 : (4 - index) * 60);
    const reset = RESET - (index === 1 ? 600 : 0);
    const end = index === 0 ? 5 : index === 3 ? 9 : null;
    return {
      schema_version: "1.0",
      device: { id, display_name: id, os: index === 3 ? "Darwin" : "Windows", arch: index === 3 ? "arm64" : "AMD64" },
      account_fingerprint: index === 3 ? "sha256:second" : "sha256:main",
      plan_type: index === 3 ? "team" : "plus",
      generated_at: date(seen),
      generated_at_epoch: seen,
      window: { source: "rate_limits.secondary", start_epoch: START, end_epoch: reset, resets_at: reset, resets_at_iso: date(reset) },
      rate_limits: {
        secondary: { used_percent: [56, 99, 87, 92][index], observed_at_epoch: seen, resets_at: reset },
        primary: { used_percent: [45, 88, 84, 86][index], observed_at_epoch: seen, resets_at: seen + 1800 },
      },
      totals: { weighted_cost_usd: cost, total_tokens: cost * 100, events_counted: cost, input_tokens: cost * 50 },
      by_model: {
        "gpt-5": { weighted_cost_usd: cost - 1, total_tokens: cost * 90, matched_rule: index === 3 ? "other" : "exact" },
        "some-model": { weighted_cost_usd: 1, total_tokens: cost * 10, is_fallback: true },
      },
      hourly_buckets: [{ bucket_epoch: laterHour, weighted_cost_usd: cost - 1, secondary_used_start: 30, secondary_used_end: end }],
    };
  });
  const sample = (offset, cost, secondary, reset = RESET) => ({
    ts_epoch: START + offset, cum_weighted_cost_usd: cost, secondary_used_percent: secondary, resets_at: reset,
  });
  const shared = 8 * 3600;
  snapshots[0].rate_limit_samples = [
    sample(900, 0, 0), sample(1200, 4, 4), sample(1500, 8, 8), sample(1800, 12, 12),
    sample(2100, 28, 13), // An isolated cost outlier.
    sample(shared - 200, 28, 13), sample(shared + 200, 29, 14), // A concurrent interval.
    sample(shared + 600, 200, 16, RESET - DAY), // A sample from a different reset.
  ];
  snapshots[1].rate_limit_samples = [sample(shared, 0, 13, RESET - 600), sample(shared + 300, 21, 17, RESET - 600)];
  return snapshots;
}

async function uploadAll(env, snapshots) {
  const results = await Promise.all(snapshots.map(snapshot => upload(env, snapshot)));
  for (const response of results) assert.equal(response.status, 200, await response.text());
}

test("health is public and reports auth and KV independently", async () => {
  for (const env of [{}, { API_TOKEN: "" }, { API_TOKEN: TOKEN }, { QUOTA_KV: new MemoryKV() }, { API_TOKEN: TOKEN, QUOTA_KV: new MemoryKV() }]) {
    const health = await request(env, "/api/health");
    assert.equal(health.status, 200);
    assert.deepEqual(await health.json(), {
      status: "ok", runtime: "cloudflare-worker", auth_enabled: Boolean(env.API_TOKEN), kv_bound: Boolean(env.QUOTA_KV),
    });
  }
  for (const path of ["/api/summary", "/api/devices", "/api/history"]) {
    const response = await request({}, path);
    assert.equal(response.status, 503);
    assert.match((await response.json()).hint, /QUOTA_KV/);
  }
  const snapshot = await upload({}, { device: { id: "a" }, totals: {} }, {});
  assert.equal(snapshot.status, 503);
  assert.equal((await request({}, "/api/unknown")).status, 404);
});

test("ingestion enforces Bearer, validates bytes and shape, stores weekly snapshots", async t => {
  t.mock.method(Date, "now", () => NOW * 1000);
  const kv = new MemoryKV();
  const env = { API_TOKEN: TOKEN, QUOTA_KV: kv };
  const snapshot = { device: { id: "_ LAPTOP__Pro-- " }, totals: {}, window: { resets_at_iso: WEEK + "T00:00:00Z" } };
  for (const headers of [{}, { Authorization: "Bearer bad" }, { Cookie: "cqm_token=" + encodeURIComponent(TOKEN) }]) {
    const response = await upload(env, snapshot, headers);
    assert.equal(response.status, 401);
    assert.equal(response.headers.get("WWW-Authenticate"), "Bearer");
  }
  const query = await post(env, "/api/snapshot?token=" + encodeURIComponent(TOKEN), JSON.stringify(snapshot));
  assert.equal(query.status, 401);
  for (const payload of ["{", "null", "[]", '{"device":{"id":" "},"totals":{}}', '{"device":{"id":"abc"},"totals":[]}']) {
    const response = await post(env, "/api/snapshot", payload, AUTH);
    assert.equal(response.status, 400);
  }
  const rejectedLength = await post(env, "/api/snapshot", "{}", { ...AUTH, "Content-Length": String(BODYSIZE + 1) });
  assert.equal(rejectedLength.status, 413);
  const tooManyBytes = await post(env, "/api/snapshot", "测".repeat(Math.ceil(BODYSIZE / 3)), AUTH);
  assert.equal(tooManyBytes.status, 413);
  assert.equal(kv.writes.size, 0);
  const response = await upload(env, snapshot);
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { ok: true, device_id: "laptop__pro", saved: "device_laptop__pro.json" });
  const saved = JSON.parse(kv.values.get("device:laptop__pro"));
  assert.equal(saved.device.id, "laptop__pro");
  assert.deepEqual(JSON.parse(kv.values.get("history:" + WEEK + ":laptop__pro")), saved);
  assert.deepEqual(kv.writes.get("history:" + WEEK + ":laptop__pro"), { expirationTtl: 90 * DAY });
  assert.equal(kv.writes.get("device:laptop__pro"), undefined);
  const start = '{"device":{"id":"limit"},"totals":{},"padding":"';
  const exact = await post(env, "/api/snapshot", start + "x".repeat(BODYSIZE - start.length - 2) + '"}', AUTH);
  assert.equal(exact.status, 200);
  assert.ok(kv.values.has("history:2026-07-09:limit"));
});

test("device slug and hash follow the Python collector and CLI, with generated date fallback", async () => {
  const kv = new MemoryKV();
  const env = { QUOTA_KV: kv };
  const names = ["台式机", "设计室", "Win 刘__-测试", "办公台-" + "AB".repeat(50), "零号 K", "Already-clean_01"];
  const targets = JSON.parse(python([
    "import hashlib, json, sys",
    "from codex_quota.collector import sanitize_device_id",
    "names = json.load(sys.stdin)",
    "ids = [sanitize_device_id(name) if name.isascii() else sanitize_device_id(name)[:80] + '-' + hashlib.sha256(name.encode('utf-8')).hexdigest()[:12] for name in names]",
    "print(json.dumps(ids))",
  ].join("\n"), JSON.stringify(names)));
  for (const [index, name] of names.entries()) {
    const response = await upload(env, { device: { id: name }, totals: {}, generated_at: "2026-07-08T12:00:00Z" }, {});
    assert.equal(response.status, 200);
    assert.equal((await response.json()).device_id, targets[index]);
    assert.ok(kv.values.has("history:2026-07-08:" + targets[index]));
  }
  assert.equal(new Set(targets).size, names.length);
  assert.deepEqual(await (await request(env, "/api/history")).json(), { weeks: ["2026-07-08"] });
});

test("dashboard login, cookie-authenticated refresh, all read credentials, and logout", async () => {
  const env = { API_TOKEN: TOKEN, QUOTA_KV: new MemoryKV() };
  const gate = await request(env, "/");
  assert.equal(gate.status, 200);
  const gateHtml = await gate.text();
  assert.match(gateHtml, /团队口令验证/);
  assert.match(gateHtml, /action="\/api\/login"/);
  assert.match(gateHtml, /type="password"/);
  assert.equal((await request(env, "/?token=wrong")).status, 200);
  assert.equal((await request(env, "/api/summary")).status, 401);
  assert.equal((await request(env, "/api/history")).status, 401);
  const badLogin = await post(env, "/api/login", JSON.stringify({ token: "bad" }), { "Content-Type": "application/json" });
  assert.equal(badLogin.status, 401);
  const formError = await post(env, "/api/login", new URLSearchParams({ token: "bad" }));
  assert.equal(formError.status, 401);
  assert.match(await formError.text(), /口令不正确/);

  const login = await post(env, "/api/login", JSON.stringify({ token: TOKEN }), { "Content-Type": "application/json" });
  assert.equal(login.status, 200);
  assert.deepEqual(await login.json(), { ok: true });
  const setCookie = login.headers.get("Set-Cookie");
  assert.equal(setCookie, "cqm_token=" + encodeURIComponent(TOKEN) + "; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000; Secure");
  const Cookie = setCookie.split(";")[0];
  const form = await post(env, "/api/login", new URLSearchParams({ token: TOKEN }));
  assert.equal(form.status, 302);
  assert.equal(form.headers.get("Location"), "/");
  assert.equal(form.headers.get("Set-Cookie"), setCookie);
  const insecure = await post(env, "http://localhost/api/login", new URLSearchParams({ token: TOKEN }));
  assert.equal(insecure.status, 302);
  assert.equal(insecure.headers.get("Set-Cookie"), setCookie.replace("; Secure", ""));
  const deepLink = await request(env, "/dashboard?" + new URLSearchParams({ token: TOKEN }));
  assert.equal(deepLink.status, 302);
  assert.equal(deepLink.headers.get("Location"), "/");
  assert.equal(deepLink.headers.get("Set-Cookie"), setCookie);
  assert.equal(deepLink.headers.get("Referrer-Policy"), "no-referrer");

  const dashboard = await request(env, "/", { headers: { Cookie } });
  assert.equal(dashboard.status, 200);
  assert.equal(dashboard.headers.get("Cache-Control"), "no-store");
  const dashboardHtml = await dashboard.text();
  assert.match(dashboardHtml, /"api_url":"\/api\/summary","auto_refresh":true/);
  assert.match(dashboardHtml, /id="refresh"/);
  assert.match(dashboardHtml, /退出登录/);
  for (const path of ["/api/summary", "/api/devices", "/api/history"]) {
    for (const [query, headers] of [["", { Cookie }], ["?" + new URLSearchParams({ token: TOKEN }), {}], ["", AUTH]]) {
      const response = await request(env, path + query, { headers });
      assert.equal(response.status, 200);
      const body = await response.json();
      assert.deepEqual(path === "/api/history" ? body.weeks : body.devices, []);
    }
  }
  assert.equal((await request(env, "/api/summary", { headers: { Cookie: "cqm_token=%zz" } })).status, 401);
  const logout = await post(env, "/api/logout", new URLSearchParams({ redirect: "1" }), { Cookie });
  assert.equal(logout.status, 302);
  assert.equal(logout.headers.get("Location"), "/");
  assert.equal(logout.headers.get("Set-Cookie"), "cqm_token=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Secure");
  assert.match(await (await request(env, "/")).text(), /团队口令验证/);
});

test("the open dashboard is byte-for-byte the current Python dashboard", async () => {
  const response = await request({ QUOTA_KV: new MemoryKV() }, "/dashboard");
  assert.equal(response.status, 200);
  const expected = python([
    "import sys",
    "from codex_quota.dashboard import render_dashboard_html",
    "sys.stdout.buffer.write(render_dashboard_html(summary=None, api_url='/api/summary').encode('utf-8'))",
  ].join("\n"));
  assert.equal(await response.text(), expected);
});

test("four concurrent devices calibrate solo samples, exclude outliers, and retain Web/App residual", async t => {
  t.mock.method(Date, "now", () => NOW * 1000);
  const kv = new MemoryKV({ emptyPage: true });
  const env = { API_TOKEN: TOKEN, QUOTA_KV: kv };
  await uploadAll(env, fixture());
  assert.equal(kv.writes.size, 8);
  const response = await request(env, "/api/summary", { headers: AUTH });
  assert.equal(response.status, 200);
  const data = await response.json();
  assert.deepEqual(kv.listCalls, [
    { prefix: "device:", cursor: undefined }, { prefix: "device:", cursor: "2" }, { prefix: "device:", cursor: "gap:2" },
  ]);
  assert.equal(data.window.resets_at, RESET);
  assert.equal(data.window.elapsed_days, 3);
  assert.equal(data.account.plan_type, "team");
  assert.equal(data.account.monitored_quota_points, 72);
  assert.equal(data.account.residual_quota_points, 20);
  assert.equal(data.account.residual_share_of_used_percent, 20 / 92 * 100);
  assert.equal(data.account.secondary_used_percent, 92);
  assert.equal(data.account.primary_used_percent, 86);
  assert.equal(data.account.member_limit_percent, 25);
  assert.equal(data.account.members_exceeded_count, 1);
  assert.equal(data.account.members_approaching_count, 1);
  assert.equal(data.account.members_projected_exceed_count, 2);
  assert.deepEqual(data.calibration, {
    status: "calibrated", usd_per_percent: 1, confidence: "high",
    solo_intervals_used: 3, solo_delta_percent_total: 12, solo_delta_cost_usd_total: 12, manual_override: false,
    note: "根据单设备活跃区间估算。",
  });
  assert.deepEqual(data.devices.map(device => [device.device_id, device.quota_points_used, device.limit_status, device.projected_quota_points]), [
    ["desk-win", 29, "exceeded", 67.67], ["render-win", 21, "approaching", 49],
    ["shop-win", 16, "ok", 37.33], ["travel-mac", 6, "ok", 14],
  ]);
  assert.equal(data.devices[1].daily_budget_to_limit, 1);
  assert.equal(data.devices[0].stale_hours_ago, 26);
  assert.equal(data.devices[3].share_of_monitored_percent, 6 / 72 * 100);
  assert.equal(data.devices[3].share_of_used_percent, 6 / 92 * 100);
  assert.deepEqual(data.alerts.map(alert => alert.code), [
    "CRIT_WEEKLY_QUOTA", "HIGH_PRIMARY_QUOTA", "MIXED_ACCOUNTS", "STALE_DEVICES",
    "MEMBER_QUOTA_EXCEEDED", "MEMBER_QUOTA_NEAR_LIMIT", "MEMBER_PACE_WARNING", "MEMBER_PACE_WARNING",
  ]);
  assert.deepEqual(data.timeline[0].by_device, { "desk-win": 28, "render-win": 20, "shop-win": 15, "travel-mac": 5 });
  assert.equal(data.timeline[0].secondary_used_percent, 9);
  assert.equal(data.models[0].matched_rule, null);
  assert.equal(data.models[0].weighted_cost_usd, 68);
  assert.equal(data.models[1].is_fallback, true);
});

test("member rules, mixed-window grouping, manual calibration, and historical lookup", async t => {
  t.mock.method(Date, "now", () => NOW * 1000);
  const kv = new MemoryKV({ pageSize: 1, emptyPage: true });
  const env = {
    QUOTA_KV: kv, MEMBER_LIMIT_PERCENT: "27", USD_PER_PERCENT: "2",
    WARN_THRESHOLD: "91", CRIT_THRESHOLD: "94", STALE_HOURS: "1",
  };
  const base = fixture();
  const past = structuredClone(base[0]);
  past.device.id = "desk-retired";
  past.window.resets_at_iso = "2026-07-06T00:00:00Z";
  past.window.resets_at -= 7 * DAY;
  const members = {
    "desk-win": { display_name: "林工", limit_percent: 12 },
    "desk-retired": { group_as: "陈工", limit_percent: 16 },
    "render-win": { group_as: "陈工", limit_percent: 15 },
    "travel-mac": { group_as: "陈工", limit_percent: 20 },
  };
  env.MEMBERS_CONFIG_JSON = JSON.stringify({ default_limit_percent: 30, members });
  await uploadAll(env, [...base, past]);
  const response = await request(env, "/api/summary");
  assert.equal(response.status, 200);
  const data = await response.json();
  assert.equal(data.calibration.confidence, "manual");
  assert.equal(data.account.monitored_quota_points, 36);
  assert.equal(data.account.residual_quota_points, 56);
  assert.equal(data.account.member_limit_percent, 30);
  assert.deepEqual(data.devices.map(row => [row.id, row.member_name, row.member_limit_percent, row.limit_status]), [
    ["desk-win", "林工", 12, "exceeded"], ["desk-retired", "陈工", 15, "approaching"], ["shop-win", "shop-win", 30, "ok"],
  ]);
  const merged = data.devices[1];
  assert.equal(merged.os, null);
  assert.equal(merged.account_fingerprint, null);
  assert.equal(merged.window_aligned, true);
  assert.equal(merged.weighted_cost_usd, 27);
  assert.equal(data.timeline[0].by_device["desk-retired"], 25);
  assert.ok(data.alerts.some(alert => alert.code === "HIGH_WEEKLY_QUOTA"));
  assert.deepEqual(await (await request(env, "/api/history")).json(), { weeks: [WEEK, "2026-07-06"] });
  const archive = await request(env, "/api/history?week=" + WEEK);
  assert.equal(archive.status, 200);
  const archived = await archive.json();
  assert.equal(archived.history_week, WEEK);
  assert.equal(archived.devices.find(row => row.member_name === "陈工").device_id, "render-win");
  const pastData = await (await request(env, "/api/history?week=2026-07-06")).json();
  assert.deepEqual(pastData.devices.map(row => row.device_id), ["desk-retired"]);
  assert.equal((await request(env, "/api/history?week=2026-07-20")).status, 404);
  assert.equal((await request(env, "/api/history?week=2026-02-30")).status, 400);
  assert.equal((await request(env, "/api/history?week=")).status, 400);
  await kv.put("config:members", JSON.stringify({ default_limit_percent: 28, members: { "shop-win": { display_name: "车间" } } }));
  const fromKv = await (await request(env, "/api/devices")).json();
  assert.equal(fromKv.devices[0].member_limit_percent, 28);
  assert.equal(fromKv.devices.find(row => row.device_id === "shop-win").member_name, "车间");
  env.MEMBERS_CONFIG_JSON = "{";
  assert.equal((await request(env, "/api/summary")).status, 200);
  await kv.delete("config:members");
  assert.equal((await request(env, "/api/summary")).status, 503);
});

test("history paginates across empty pages and applies current authenticated member rules", async t => {
  t.mock.method(Date, "now", () => NOW * 1000);
  const kv = new MemoryKV({ pageSize: 1, emptyPage: true });
  const env = { QUOTA_KV: kv, API_TOKEN: TOKEN };
  const snapshots = fixture();
  const old = structuredClone(snapshots[0]);
  old.window.resets_at_iso = "2026-07-06T12:00:00Z";
  old.window.resets_at -= 7 * DAY;
  old.window.end_epoch = old.window.resets_at;
  old.window.start_epoch -= 7 * DAY;
  await uploadAll(env, [old]);
  await uploadAll(env, snapshots);
  for (const key of ["history:2026-02-30:bad", "history:2026-06-22:", "history:2026-06-29:bad:extra"]) {
    await kv.put(key, "{}");
  }
  assert.equal((await request(env, "/api/history")).status, 401);
  const cookie = { Cookie: "cqm_token=" + encodeURIComponent(TOKEN) };
  const response = await request(env, "/api/history", { headers: cookie });
  assert.deepEqual(await response.json(), { weeks: [WEEK, "2026-07-06"] });
  assert.ok(kv.listCalls.some(call => call.prefix === "history:" && call.cursor === "gap:1"));
  await kv.put("config:members", JSON.stringify({ default_limit_percent: 31, members: {
    "desk-win": { display_name: "北区", limit_percent: 12 },
  } }));
  const history = await request(env, "/api/history?" + new URLSearchParams({ week: "2026-07-06", token: TOKEN }));
  const archived = await history.json();
  assert.equal(archived.history_week, "2026-07-06");
  assert.equal(archived.account.member_limit_percent, 31);
  assert.equal(archived.devices[0].member_name, "北区");
  assert.equal(archived.devices[0].member_limit_percent, 12);
  for (const date of ["2026-02-30", "../device", "20260706", "0000-01-01", ""]) {
    assert.equal((await request(env, "/api/history?" + new URLSearchParams({ week: date }), { headers: AUTH })).status, 400);
  }
  assert.equal((await request(env, "/api/history?week=2026-07-20", { headers: AUTH })).status, 404);
});

function adminJson(env, method, path, body, headers = AUTH) {
  return request(env, path, { method, body: JSON.stringify(body), headers: { "Content-Type": "application/json", ...headers } });
}

test("member config uses KV first, keeps every raw device, and recomputes with saved rules", async t => {
  t.mock.method(Date, "now", () => NOW * 1000);
  const kv = new MemoryKV();
  const env = {
    QUOTA_KV: kv, API_TOKEN: TOKEN, MEMBER_LIMIT_PERCENT: "29", USD_PER_PERCENT: "1",
    MEMBERS_CONFIG_JSON: JSON.stringify({ default_limit_percent: 25, members: { "desk-win": { display_name: "环境配置" } } }),
  };
  await uploadAll(env, fixture());
  const route = "/api/members-config";
  assert.equal((await request(env, route)).status, 401);
  assert.equal((await adminJson(env, "PUT", route, { members: {} }, {})).status, 401);
  const initial = await (await request(env, route, { headers: AUTH })).json();
  assert.equal(initial.editable, true);
  assert.equal(initial.config.members["desk-win"].display_name, "环境配置");
  assert.equal(initial.devices.length, 4);
  const payload = {
    default_limit_percent: 30, members: {
      "desk-win": { display_name: " 林工 ", limit_percent: 13 },
      "render-win": { group_as: "设计组", limit_percent: 17 },
      "travel-mac": { group_as: "设计组", limit_percent: 19 },
      "shop-win": { display_name: " ", limit_percent: null, group_as: "" },
    },
  };
  for (const invalid of [
    null, {}, { members: [] }, { default_limit_percent: null, members: {} },
    { default_limit_percent: 0.5, members: {} }, { default_limit_percent: 101, members: {} },
    { members: { "desk-win": null } }, { members: { "desk-win": { limit_percent: true } } },
    { members: { "desk-win": { limit_percent: 0.5 } } }, { members: { "desk-win": { limit_percent: 101 } } },
    { members: { "desk-win": { display_name: 1 } } }, { members: { "desk-win": { group_as: null } } },
  ]) {
    assert.equal((await adminJson(env, "PUT", route, invalid)).status, 400);
  }
  assert.equal((await request(env, route, { method: "PUT", body: "{", headers: AUTH })).status, 400);
  assert.equal((await request(env, route, { method: "PUT", body: "x".repeat(256 * 1024 + 1), headers: AUTH })).status, 413);
  assert.ok(!kv.values.has("config:members"));
  const Cookie = "cqm_token=" + encodeURIComponent(TOKEN);
  const savedResponse = await adminJson(env, "PUT", route, payload, { Cookie });
  assert.equal(savedResponse.status, 200);
  const saved = await savedResponse.json();
  assert.deepEqual(saved.config, JSON.parse(kv.values.get("config:members")));
  assert.deepEqual(saved.config.members["desk-win"], { display_name: "林工", limit_percent: 13 });
  assert.ok(!Object.hasOwn(saved.config.members, "shop-win"));
  const grouped = saved.summary.devices.find(row => row.member_name === "设计组");
  assert.equal(grouped.member_limit_percent, 17);
  assert.equal(grouped.quota_points_used, 27);
  const resolved = await (await request(env, "/api/summary", { headers: AUTH })).json();
  assert.deepEqual(resolved, saved.summary);
  const manage = await (await request(env, route + "?" + new URLSearchParams({ token: TOKEN }))).json();
  assert.deepEqual(manage.config, saved.config);
  assert.equal(manage.devices.length, 4);
  assert.deepEqual(manage.devices.find(row => row.id === "desk-win"), {
    id: "desk-win", raw_display_name: "desk-win", display_name: "林工", os: "Windows", arch: "AMD64",
    last_seen_iso: fixture()[0].generated_at, quota_points_used: 29, member_limit_percent: 13, limit_status: "exceeded",
    configured_display_name: "林工", configured_limit_percent: 13, configured_group_as: "",
  });
  assert.equal(manage.devices.find(row => row.id === "travel-mac").configured_group_as, "设计组");
  assert.equal(manage.devices.find(row => row.id === "travel-mac").quota_points_used, 6);
  assert.equal(manage.devices.find(row => row.id === "shop-win").configured_limit_percent, null);
  const replaced = await adminJson(env, "POST", route, { members: {} });
  assert.equal(replaced.status, 200);
  assert.deepEqual((await replaced.json()).config, { default_limit_percent: 29, members: {} });
});

test("both device deletion routes authenticate and prune only the requested live data and active archive", async t => {
  t.mock.method(Date, "now", () => NOW * 1000);
  const kv = new MemoryKV();
  const env = { QUOTA_KV: kv, API_TOKEN: TOKEN, MEMBERS_CONFIG_JSON: JSON.stringify({ members: {
    "desk-win": { display_name: "保留归档" }, "travel-mac": { display_name: "旅行设备" },
  } }) };
  const base = fixture();
  const previous = structuredClone(base[0]);
  previous.window.resets_at_iso = "2026-07-06T00:00:00Z";
  previous.window.resets_at -= 7 * DAY;
  await uploadAll(env, [previous]);
  await uploadAll(env, base);
  const preflight = await request(env, "/api/devices/delete", { method: "OPTIONS" });
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get("Access-Control-Allow-Methods"), "GET, POST, PUT, DELETE, OPTIONS");
  assert.equal(preflight.headers.get("Access-Control-Allow-Headers"), "Authorization, Content-Type");
  for (const [method, path] of [["DELETE", "/api/devices/desk-win"], ["POST", "/api/devices/delete"]]) {
    assert.equal((await request(env, path, { method })).status, 401);
  }
  for (const id of ["../device", "_bad", "BAD", "a\n", "a".repeat(129)]) {
    assert.equal((await request(env, "/api/devices/" + encodeURIComponent(id), { method: "DELETE", headers: AUTH })).status, 400);
    assert.equal((await adminJson(env, "POST", "/api/devices/delete", { device_id: id })).status, 400);
  }
  const query = new URLSearchParams({ include_current_history: "1", prune_config: "1", token: TOKEN });
  const deleted = await request(env, "/api/devices/%64esk-win?" + query, { method: "DELETE" });
  assert.equal(deleted.status, 200);
  const result = await deleted.json();
  assert.equal(result.deleted, "desk-win");
  assert.ok(!result.summary.devices.some(item => item.id === "desk-win"));
  assert.ok(!kv.values.has("device:desk-win"));
  assert.ok(!kv.values.has("history:" + WEEK + ":desk-win"));
  assert.ok(kv.values.has("history:2026-07-06:desk-win"));
  assert.equal(JSON.parse(kv.values.get("config:members")).members["desk-win"], undefined);
  const Cookie = "cqm_token=" + encodeURIComponent(TOKEN);
  const postDelete = await adminJson(env, "POST", "/api/devices/delete", {
    device_id: "travel-mac", prune_config: true, include_current_history: true,
  }, { Cookie });
  assert.equal(postDelete.status, 200);
  assert.ok(!(await postDelete.json()).summary.devices.some(item => item.id === "travel-mac"));
  assert.ok(!kv.values.has("history:" + WEEK + ":travel-mac"));
  assert.ok(kv.values.has("history:" + WEEK + ":shop-win"));
  assert.deepEqual(JSON.parse(kv.values.get("config:members")).members, {});
  const oldPeer = structuredClone(previous);
  oldPeer.device.id = "old-peer";
  await uploadAll(env, [oldPeer]);
  for (const id of ["render-win", "shop-win"]) {
    await request(env, "/api/devices/" + id, { method: "DELETE", headers: AUTH });
  }
  const retry = await request(env, "/api/devices/desk-win?" + query, { method: "DELETE" });
  assert.equal(retry.status, 200);
  assert.ok(kv.values.has("history:2026-07-06:desk-win"));
});

test("complete summary matches Python on the same multi-device fixture and options", async t => {
  t.mock.method(Date, "now", () => NOW * 1000);
  const snapshots = fixture();
  const variants = [
    {},
    { members_config: { default_limit_percent: 23.5, members: {
      "shop-win": { group_as: "支持组", limit_percent: 24 },
      "travel-mac": { group_as: "支持组", limit_percent: 22 },
    } } },
    { usd_per_percent: 2, warn_threshold: 93, crit_threshold: 100, member_limit_percent: 10.625, stale_hours: 27 },
  ];
  const expected = JSON.parse(python([
    "import json, sys",
    "from codex_quota.aggregator import aggregate_snapshots",
    "payload = json.load(sys.stdin)",
    "print(json.dumps([aggregate_snapshots(payload['snapshots'], now_epoch=payload['now'], **options) for options in payload['variants']]))",
  ].join("\n"), JSON.stringify({ snapshots, now: NOW, variants })));
  for (const [index, options] of variants.entries()) {
    const env = { QUOTA_KV: new MemoryKV() };
    if (options.members_config) env.MEMBERS_CONFIG_JSON = JSON.stringify(options.members_config);
    for (const key of ["usd_per_percent", "warn_threshold", "crit_threshold", "member_limit_percent", "stale_hours"]) {
      if (Object.hasOwn(options, key)) env[key.toUpperCase()] = String(options[key]);
    }
    await uploadAll(env, snapshots);
    const response = await request(env, "/api/summary");
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), expected[index]);
  }
});

test("uncalibrated quota allocation, window matching, and half-day projection boundary", async t => {
  const clock = t.mock.method(Date, "now", () => (START + DAY / 2 - 1) * 1000);
  const [older, recent] = fixture().slice(0, 2);
  delete older.rate_limit_samples;
  delete recent.rate_limit_samples;
  older.window.resets_at = RESET - 601;
  recent.window.resets_at = RESET;
  older.window.resets_at_iso = date(older.window.resets_at);
  recent.window.resets_at_iso = WEEK + "T00:00:00Z";
  const env = { QUOTA_KV: new MemoryKV() };
  await uploadAll(env, [older, recent]);
  const before = await (await request(env, "/api/summary")).json();
  assert.equal(before.calibration.confidence, "uncalibrated");
  assert.equal(before.account.residual_quota_points, null);
  assert.equal(before.devices[0].quota_points_used, 99);
  assert.equal(before.devices[0].projected_quota_points, null);
  assert.equal(before.devices[1].window_aligned, false);
  assert.equal(before.devices[1].quota_points_used, 0);
  clock.mock.mockImplementation(() => (START + DAY / 2) * 1000);
  const at = await (await request(env, "/api/summary")).json();
  assert.equal(at.devices[0].projected_quota_points, 100);
  assert.equal(at.devices[1].projected_quota_points, null);
});
