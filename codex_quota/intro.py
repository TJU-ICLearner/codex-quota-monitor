"""Render the self-contained Codex Quota Monitor product introduction."""

from __future__ import annotations

from html import escape
from pathlib import Path

from .dashboard import _html_document, _write_html, build_demo_summary


_TITLE = "Codex Quota Monitor · 成员周额度监控工具"

_INTRO_CSS = """
.cqm-intro { display: grid; grid-template-columns: minmax(0,1fr); gap: clamp(22px, 4vw, 48px); }
.cqm-hero {
  display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(300px, .85fr); align-items: center;
  gap: clamp(20px, 4vw, 48px); padding: clamp(20px, 4vw, 52px); border-radius: 18px;
  color: #f0fbfb; background: radial-gradient(ellipse at 85% 18%, #164c4b, transparent 57%),
  repeating-linear-gradient(90deg, #ffffff08 0 1px, transparent 1px 34px),
  linear-gradient(115deg, #101e30, #123a3d);
}
.cqm-brand { display: flex; gap: 9px; align-items: center; color: #a8e4d6; font-weight: 750; font-size: 14px; }
.cqm-brand svg { width: 27px; height: 27px; }
.cqm-hero h1 { font-size: clamp(28px, 4.5vw, 58px); line-height: 1.1; letter-spacing: -.06em; margin-top: 13px; text-wrap: balance; }
.cqm-tagline { color: #c7dedb; font-size: clamp(14px, 1.7vw, 20px); margin: 15px 0 18px; }
.cqm-badges { display: flex; gap: 6px; flex-wrap: wrap; }
.cqm-hero .cqm-badge { color: #ddf3f0; border-color: #528483; background: #ffffff09; }
.cqm-preview { --cqm-remaining: #3b555d; align-self: stretch; min-width: 0; border: 1px solid #528483; border-radius: 14px; padding: clamp(13px, 2.2vw, 24px); background: #0e252ae6; }
.cqm-preview-header, .cqm-preview-metric { display: flex; justify-content: space-between; flex-wrap: wrap; align-items: baseline; gap: 6px 10px; }
.cqm-preview-header h2 { font-size: 14px; }
.cqm-preview-metric { margin: 9px 0 11px; }
.cqm-preview-metric strong { font-size: clamp(27px, 4.5vw, 49px); line-height: 1.12; letter-spacing: -.065em; }
.cqm-preview-caption, .cqm-chart-caption { font-size: 12px; }
.cqm-preview-caption, .cqm-preview small { color: #bfdad7; }
.cqm-preview .cqm-bar { background: #3b555d; }
.cqm-preview .cqm-key { box-shadow: 0 0 0 1px #ffffff24; }
.cqm-preview-legend { display: grid; gap: 5px; margin-top: 11px; font-size: 12px; }
.cqm-legend-row, .cqm-labeled-key { display: flex; align-items: baseline; gap: 6px; min-width: 0; }
.cqm-legend-row { justify-content: space-between; }
.cqm-legend-row strong { white-space: nowrap; }
.cqm-labeled-key { overflow-wrap: anywhere; }
.cqm-labeled-key .cqm-key { align-self: center; }
.cqm-section-head { display: grid; gap: 6px; margin-bottom: 13px; }
.cqm-section-head h2 { font-size: clamp(21px, 3.1vw, 32px); letter-spacing: -.03em; }
.cqm-grid-3, .cqm-grid-2 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.cqm-grid-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.cqm-pain { display: grid; align-content: start; gap: 9px; }
.cqm-pain p { color: var(--cqm-muted); }
.cqm-pain svg { display: block; width: 100%; height: 74px; color: var(--cqm-ink); }
.cqm-pain text { fill: var(--cqm-ink); font: 11px system-ui, sans-serif; }
.cqm-baseline { stroke: var(--cqm-line); }
.cqm-algorithm { min-width: 0; }
.cqm-formulas { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 13px; align-content: start; }
.cqm-formula { display: grid; gap: 5px; align-content: start; }
.cqm-equation { background: var(--background, var(--cqm-page-default)); padding: 8px 10px; border-radius: 6px; overflow-wrap: anywhere; }
.cqm-equation code { line-height: 1.85; }
.cqm-formula p, .cqm-simulator p { color: var(--cqm-muted); font-size: 12px; }
.cqm-simulator { display: grid; gap: 12px; align-content: start; }
.cqm-controls { display: grid; gap: 8px; }
.cqm-slider { display: grid; align-items: center; grid-template-columns: minmax(0, 1fr) minmax(65px, 40%) 52px; gap: 6px; font-size: 12px; }
.cqm-slider input { width: 100%; min-width: 0; margin: 0; accent-color: var(--cqm-accent); cursor: pointer; }
.cqm-slider output { text-align: right; }
.cqm-sim-grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 9px; }
.cqm-sim-limit { width: min(100%, 520px); }
.cqm-sim-member {
  min-width: 0; padding: 9px 11px; border: 1px solid var(--cqm-line); border-radius: 8px;
}
.cqm-sim-member[data-member-status="exceeded"] {
  border-left: 3px solid #ef4444; background: rgba(239, 68, 68, 0.09);
}
.cqm-sim-member-note { display: flex; gap: 5px; align-items: baseline; flex-wrap: wrap; margin-top: 7px; }
.cqm-sim-member .cqm-slider span { overflow-wrap: anywhere; }
.cqm-simulator .cqm-section-head { margin-bottom: 0; }
.cqm-diagram { display: block; width: 100%; min-width: 770px; }
.cqm-diagram .node { fill: var(--cqm-surface); stroke: var(--cqm-line); stroke-width: 1.3; }
.cqm-diagram .sync-node { fill: color-mix(in srgb, var(--cqm-accent) 9%, var(--cqm-surface)); }
.cqm-diagram .connector { fill: none; stroke: var(--cqm-accent); stroke-width: 1.7; }
.cqm-diagram .arrow { fill: var(--cqm-accent); }
.cqm-diagram .title { fill: var(--cqm-ink); font: 700 15px system-ui, sans-serif; }
.cqm-diagram .caption { fill: var(--cqm-muted); font: 12px system-ui, sans-serif; }
.cqm-diagram .icon { fill: none; stroke: var(--cqm-accent); stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
.cqm-privacy { border-top: 3px solid var(--cqm-privacy-color); }
.cqm-privacy.ok { --cqm-privacy-color: var(--cqm-series-a); }
.cqm-privacy.restricted { --cqm-privacy-color: #b75f69; }
.cqm-privacy ul { margin: 7px 0 0; padding-inline-start: 19px; }
.cqm-privacy li { margin: 3px 0; }
.cqm-privacy p { margin-top: 7px; font-size: 12px; }
.cqm-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.cqm-tabs button[aria-selected="true"] {
  background: color-mix(in srgb, var(--cqm-accent) 15%, var(--cqm-surface));
  border-color: var(--cqm-accent); box-shadow: inset 0 -2px var(--cqm-accent);
}
.cqm-steps { display: grid; gap: 12px; list-style: none; padding: 0; margin: 0; }
.cqm-step h3 { margin-bottom: 7px; }
.cqm-step p { color: var(--cqm-muted); font-size: 12px; margin-top: 7px; }
.cqm-step h4 { font-size: 12px; margin: 0 0 4px; }
.cqm-codebox { display: flex; flex-wrap: wrap; gap: 5px; align-items: flex-start; min-width: 0; border-radius: 7px; background: var(--background, var(--cqm-page-default)); padding: 7px; }
.cqm-codebox pre { flex: 1 1 190px; min-width: 0; margin: 0; padding: 3px; overflow-x: auto; }
.cqm-codebox button { margin-inline-start: auto; padding: 4px 7px; font-size: 11px; }
.cqm-copy-status { min-height: 1.5em; margin-top: 5px; font-size: 12px; color: var(--cqm-muted); }
@media (max-width: 760px) {
  .cqm-hero, .cqm-formulas { grid-template-columns: minmax(0,1fr); }
  .cqm-preview { align-self: auto; }
}
@media (max-width: 560px) {
  .cqm-grid-3, .cqm-grid-2, .cqm-sim-grid { grid-template-columns: minmax(0,1fr); }
  .cqm-slider { grid-template-columns: minmax(0,1fr) minmax(55px,35%) 45px; }
}
"""

_INTRO_BODY = """
<main class="cqm-page cqm-intro">
  <header class="cqm-hero">
    <div>
      <p class="cqm-brand">
        <svg aria-hidden="true" viewBox="0 0 28 28" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="24" height="24" rx="7"/><path d="M7 19h14M8 16l4-5 4 3 4-7m-3 0h3v3"/></svg>
        Codex Quota Monitor
      </p>
      <h1>同一账号，按成员独立分账</h1>
      <p class="cqm-tagline">一台设备对应一名成员。三台 Windows 和一台 Mac 同时运行，每个人用了多少、离红线多远，一眼就能看清。</p>
      <div class="cqm-badges">
        <span class="cqm-badge">Python 3 零依赖</span><span class="cqm-badge">macOS / Linux / Windows</span>
        <span class="cqm-badge">25% 成员红线</span><span class="cqm-badge">渐变标红与节奏预警</span>
        <span class="cqm-badge">一键复制群播报</span>
        <span class="cqm-badge">零正文隐私红线</span>
      </div>
    </div>
    <section class="cqm-preview cqm-number" aria-labelledby="preview-title">
      <header class="cqm-preview-header">
        <h2 id="preview-title">实测效果预览</h2><span class="cqm-badge" id="preview-source"></span>
      </header>
      <div class="cqm-preview-metric"><strong id="preview-percent">—</strong><span class="cqm-preview-caption">账号周额度已用</span></div>
      <div class="cqm-bar" id="preview-bar"></div>
      <div class="cqm-preview-legend" id="preview-legend"></div>
      <small id="preview-note"></small>
      <noscript><p>启用 JavaScript 以查看汇总预览。</p></noscript>
    </section>
  </header>

  <section aria-labelledby="pain-title">
    <header class="cqm-section-head"><h2 id="pain-title">为什么不能直接看单机增幅或裸 Token？</h2></header>
    <div class="cqm-grid-3">
      <article class="cqm-panel cqm-pain">
        <h3>并发串账</h3>
        <svg aria-hidden="true" viewBox="0 0 215 66" preserveAspectRatio="xMinYMid meet">
          <path class="cqm-baseline" d="M0 54h208" fill="none"/>
          <path d="M5 50h56q18 0 33-13l21-17q17-12 37-12h55" fill="none" stroke="var(--cqm-series-a)" stroke-width="2.6"/>
          <path d="M57 57l13-8 22 1 22-9 16 2 18-7" fill="none" stroke="var(--cqm-series-b)" stroke-width="2"/>
          <circle cx="43" cy="50" r="3.5" fill="var(--cqm-series-a)"/><circle cx="168" cy="8" r="3.5" fill="var(--cqm-series-a)"/>
          <text x="25" y="39">20%</text><text x="181" y="25">38%</text>
        </svg>
        <p>两台 Windows 工作机同时运行，官方 <code class="cqm-code">secondary.used_percent</code> 从 20% 跳到 38%。两台设备看到的是同一个账号的变化，单台日志无法独立归因。</p>
      </article>
      <article class="cqm-panel cqm-pain">
        <h3>裸 Token 失真</h3>
        <svg aria-hidden="true" viewBox="0 0 215 66" preserveAspectRatio="xMinYMid meet">
          <text x="0" y="13">缓存输入</text><rect x="63" y="5" width="5" height="9" rx="2" fill="var(--cqm-series-a)"/>
          <text x="0" y="34">未命中输入</text><rect x="63" y="25" width="33" height="9" rx="2" fill="var(--cqm-series-b)"/>
          <text x="0" y="55">输出</text><rect x="63" y="46" width="105" height="9" rx="2" fill="var(--cqm-series-c)"/>
        </svg>
        <p>以 GPT‑5.4 的权重为例，未命中输入和输出的单位成本分别是缓存输入的 10 倍和 60 倍。裸 Token 总量会掩盖这种差异。</p>
      </article>
      <article class="cqm-panel cqm-pain">
        <h3>网页 / 手机端黑盒</h3>
        <svg aria-hidden="true" viewBox="0 0 215 66" preserveAspectRatio="xMinYMid meet" fill="none" stroke="var(--cqm-residual)" stroke-width="1.7" stroke-linejoin="round">
          <rect x="1" y="9" width="82" height="42" rx="4"/><path d="M1 19h82M26 57h34m-25-6v6m16-6v6"/>
          <rect x="102" y="3" width="30" height="54" rx="5"/><path d="M111 49h12m22-18h42" stroke-dasharray="4 4"/>
          <circle cx="200" cy="31" r="11"/><path d="M193 38l14-14"/>
        </svg>
        <p>ChatGPT Web / iOS App 的活动不会写入本地 Codex 会话日志。这部分用量与其他未采集活动一起体现在校准后的残差里。</p>
      </article>
    </div>
  </section>

  <section aria-labelledby="algorithm-title">
    <header class="cqm-section-head"><h2 id="algorithm-title">周额度如何分到每名成员</h2></header>
    <div class="cqm-algorithm">
      <div class="cqm-panel cqm-formulas">
        <article class="cqm-formula">
          <h3>计算成员的加权成本</h3>
          <div class="cqm-equation"><code class="cqm-code">C<sub>i</sub> = ∑ (Uncached&nbsp;In × P<sub>in</sub> + Cached&nbsp;In × P<sub>cache</sub> + Output × P<sub>out</sub>)</code></div>
          <p>按模型和 Token 类型换算为等价成本，用作成员之间的分摊权重。</p>
        </article>
        <article class="cqm-formula">
          <h3>按成本占比拆分并发用量</h3>
          <div class="cqm-equation"><code class="cqm-code">U<sub>i</sub> = U<sub>monitored</sub> × C<sub>i</sub> / ∑<sub>j</sub> C<sub>j</sub></code></div>
          <p>每名成员分到已监控周额度中的一部分，单位为账号百分点。</p>
        </article>
        <article class="cqm-formula">
          <h3>用单机独跑窗口校准残差</h3>
          <div class="cqm-equation"><code class="cqm-code">k = ∑ ΔC<sub>solo</sub> / ∑ ΔU<sub>solo</sub><br>U<sub>residual</sub> = max(0, U<sub>total</sub> − ∑ C<sub>j</sub> / k)</code></div>
          <p>用已观察到的官方额度增量拟合 k。残差包含所有未监控来源，也可能包含估算误差。</p>
        </article>
      </div>
    </div>
  </section>

  <section class="cqm-panel cqm-simulator" aria-labelledby="sim-title">
    <header class="cqm-section-head">
      <h2 id="sim-title">交互式成员红线模拟器</h2>
      <p>拖动成员的周额度用量或调整红线，查看用量怎样从冷绿过渡到琥珀、橙红和深红。模拟按已过 4.5 天的节奏推算全周。</p>
    </header>
    <label class="cqm-slider cqm-sim-limit" for="sim-limit">
      <span>单成员警告红线 (%)</span>
      <input id="sim-limit" type="range" min="5" max="100" step="1" value="25">
      <output for="sim-limit" id="sim-limit-value">25%</output>
    </label>
    <div class="cqm-sim-grid" id="sim-members"></div>
    <p id="sim-note" aria-live="polite"></p>
    <p>实际看板可一键复制群播报，包含账号总量、重置倒计时、各成员状态和 Web / App 残差。</p>
  </section>

  <section aria-labelledby="architecture-title">
    <header class="cqm-section-head"><h2 id="architecture-title">从本机日志到汇总看板</h2></header>
    <div class="cqm-panel cqm-scroll" tabindex="0" aria-label="系统架构图，可横向滚动">
      <svg class="cqm-diagram" viewBox="0 0 1100 242" role="img" aria-labelledby="architecture-svg-title architecture-svg-desc">
        <title id="architecture-svg-title">Codex Quota Monitor 数据流</title>
        <desc id="architecture-svg-desc">多台设备的 Codex CLI 或 IDE 写入会话日志。采集器去重并保留数值元数据，通过共享目录或 HTTP 同步，汇总校准后输出终端报表、离线看板和高水位预警。</desc>
        <defs><marker id="cqm-arrow" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto" markerUnits="userSpaceOnUse"><path class="arrow" d="M0 0l9 4.5L0 9z"/></marker></defs>
        <path class="connector" marker-end="url(#cqm-arrow)" d="M182 121h38"/>
        <path class="connector" marker-end="url(#cqm-arrow)" d="M387 121h19q10 0 10-10V63q0-10 10-10h16"/>
        <path class="connector" marker-end="url(#cqm-arrow)" d="M387 121h19q10 0 10 10v48q0 10 10 10h16"/>
        <path class="connector" marker-end="url(#cqm-arrow)" d="M641 53h18q10 0 10 10v48q0 10 10 10h16"/>
        <path class="connector" marker-end="url(#cqm-arrow)" d="M641 189h18q10 0 10-10v-48q0-10 10-10h16"/>
        <path class="connector" marker-end="url(#cqm-arrow)" d="M853 121h39"/>
        <rect class="node" x="3" y="58" width="179" height="126" rx="12"/>
        <g class="icon" transform="translate(18 73)"><rect x="0" y="0" width="23" height="15" rx="3"/><path d="m5 5 3 3-3 3m6 0h6"/></g>
        <text class="title" x="18" y="112">Codex CLI / IDE</text>
        <text class="caption" x="18" y="135">macOS / Linux / Windows</text>
        <text class="caption" x="18" y="156">~/.codex/sessions/</text>
        <text class="caption" x="18" y="173">递归读取 *.jsonl</text>
        <rect class="node" x="220" y="58" width="167" height="126" rx="12"/>
        <g class="icon" transform="translate(235 73)"><path d="M0 0h23l-8 8v6l-7 3V8z"/></g>
        <text class="title" x="235" y="112">本机采集器</text>
        <text class="caption" x="235" y="135">只读数值、去重</text>
        <text class="caption" x="235" y="156">零正文提取</text>
        <rect class="node sync-node" x="442" y="8" width="199" height="90" rx="12"/>
        <g class="icon" transform="translate(456 25)"><path d="M0 3h8l3 3h13v12H0z"/></g>
        <text class="title" x="487" y="41">共享目录</text>
        <text class="caption" x="456" y="66">iCloud / Syncthing / Dropbox</text>
        <text class="caption" x="456" y="84">Git / SMB</text>
        <rect class="node sync-node" x="442" y="144" width="199" height="90" rx="12"/>
        <g class="icon" transform="translate(456 162)"><rect x="0" y="0" width="22" height="7" rx="2"/><rect x="0" y="10" width="22" height="7" rx="2"/><path d="M4 3.5h1m-1 10h1"/></g>
        <text class="title" x="487" y="177">HTTP 汇总服务</text>
        <text class="caption" x="456" y="204">内置 serve 接收设备快照</text>
        <rect class="node" x="695" y="58" width="158" height="126" rx="12"/>
        <g class="icon" transform="translate(710 73)"><path d="M0 16h24M2 13l6-5 6 2 8-9m-5 0h5v5"/></g>
        <text class="title" x="710" y="112">汇总与校准</text>
        <text class="caption" x="710" y="135">对齐账号周窗口</text>
        <text class="caption" x="710" y="156">单机区间拟合系数 k</text>
        <rect class="node" x="892" y="58" width="204" height="126" rx="12"/>
        <g class="icon" transform="translate(907 73)"><rect x="0" y="1" width="23" height="15" rx="3"/><path d="M5 11l4-4 4 3 5-6"/></g>
        <text class="title" x="907" y="112">CLI 终端报表</text>
        <text class="caption" x="907" y="135">离线交互看板 dashboard.html</text>
        <text class="caption" x="907" y="156">高水位预警</text>
      </svg>
    </div>
  </section>

  <section aria-labelledby="privacy-title">
    <header class="cqm-section-head"><h2 id="privacy-title">快照的隐私边界</h2></header>
    <div class="cqm-grid-2">
      <article class="cqm-panel cqm-privacy ok">
        <h3>仅采集的最小元数据</h3>
        <ul><li>数值 Token 统计、模型名、时间戳</li><li>官方 <code class="cqm-code">rate_limits</code> 百分比</li><li>匿名设备名与脱敏哈希</li></ul>
      </article>
      <article class="cqm-panel cqm-privacy restricted">
        <h3>快照、传输和报表中都不包含</h3>
        <ul><li>对话提示词、代码片段、工具输出</li><li>项目本地路径 <code class="cqm-code">cwd</code></li><li>原始账号 ID、API Key</li></ul>
        <p>采集器跳过会话正文，原始账号标识仅用于在本机计算脱敏指纹。</p>
      </article>
    </div>
  </section>

  <section aria-labelledby="start-title">
    <header class="cqm-section-head"><h2 id="start-title">三步快速上手</h2><p class="cqm-muted">在项目目录运行命令。每台设备使用独立成员名。多台 Windows 也分别采集、同步和出报。</p></header>
    <div class="cqm-tabs" role="tablist" aria-label="操作系统">
      <button type="button" id="tab-macos" role="tab" aria-selected="true" aria-controls="guide-macos" data-os="macos">macOS (launchd)</button>
      <button type="button" id="tab-linux" role="tab" aria-selected="false" aria-controls="guide-linux" data-os="linux" tabindex="-1">Linux (cron)</button>
      <button type="button" id="tab-windows" role="tab" aria-selected="false" aria-controls="guide-windows" data-os="windows" tabindex="-1">Windows (Task Scheduler)</button>
    </div>
    __QUICKSTART__
    <p id="copy-status" class="cqm-copy-status" role="status"></p>
    <noscript><p>启用 JavaScript 以切换 Linux 和 Windows 命令。macOS 命令可直接选择复制。</p></noscript>
  </section>
</main>
"""

_INTRO_JS = """
function renderPreview(summary) {
  const attribution = quotaParts(summary);
  get("preview-source").textContent = summary.is_demo ? "示例数据" : "汇总数据";
  get("preview-percent").textContent = percent(attribution.used);
  weeklyBar(get("preview-bar"), attribution);
  const entries = attribution.parts.map((part) => {
    const entry = element("div", null, "cqm-legend-row");
    const amount = part.points == null ? "—" : percent(part.points) + " 占总量";
    entry.append(label(part.name, part.color), element("strong", amount));
    return entry;
  });
  entries.push(element("small", "成员红线 " + limitText(defaultMemberLimit(summary.account))
    + (attribution.used === null ? "" : " · 剩余额度 " + percent(100 - bounded(attribution.used)))));
  get("preview-legend").replaceChildren(...entries);
  get("preview-note").textContent = attribution.residual === null
    ? "未监控残差待单机独跑校准"
    : "Web / 手机 App 残差估算 " + attribution.residual.toFixed(2) + " 账号百分点";
}

const simSamples = [[27.4, "林工-Win台式机"], [22.6, "陈工-Win工作站"],
  [16.4, "王工-Mac主力"], [6.6, "周工-Win笔记本"]];
const simInputs = simSamples.map(([used, name], index) => {
  const host = element("article", null, "cqm-sim-member");
  const heading = element("label", null, "cqm-slider");
  const input = element("input");
  input.id = "sim-used-" + index;
  input.type = "range";
  input.min = "0";
  input.max = "100";
  input.step = "0.1";
  input.value = String(used);
  const output = element("output");
  output.setAttribute("for", input.id);
  heading.append(element("span", name), input, output);
  const graph = element("div");
  const note = element("p", null, "cqm-sim-member-note");
  host.append(heading, graph, note);
  get("sim-members").append(host);
  return {input, output, graph, note, host};
});
function updateSimulator() {
  const limit = get("sim-limit").valueAsNumber;
  const maxUsed = Math.max(...simInputs.map(({input}) => input.valueAsNumber));
  get("sim-limit-value").value = limitText(limit);
  const counts = {exceeded: 0, approaching: 0, pace: 0, ok: 0};
  for (const {input, output, graph, note, host} of simInputs) {
    const plan = memberPlan({quota_points_used: input.valueAsNumber}, limit, limit, 4.5, 2.5, null);
    output.value = percent(plan.used);
    host.dataset.memberStatus = plan.state;
    graph.replaceChildren(memberTrack(plan, maxUsed));
    const pace = plan.state === "pace" ? "预计达 " + percent(plan.projected)
      : plan.state === "exceeded" ? "" : "日均可用 " + percent(plan.daily) + "/天";
    note.replaceChildren(memberBadge(plan), element("span", pace));
    counts[plan.state]++;
  }
  get("sim-note").textContent = counts.exceeded + " 超限 · " + counts.approaching + " 逼近 · "
    + counts.pace + " 节奏预警 · " + counts.ok + " 安全";
}

const tabs = Array.from(document.querySelectorAll("[data-os]"));
function activateTab(selected, focus) {
  for (const tab of tabs) {
    const active = tab === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    get(tab.getAttribute("aria-controls")).hidden = !active;
  }
  get("copy-status").textContent = "";
  if (focus) selected.focus();
}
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

document.querySelectorAll("[data-copy]").forEach((button) => {
  button.addEventListener("click", async () => {
    const command = button.closest(".cqm-codebox").querySelector("code");
    const status = get("copy-status");
    try {
      await navigator.clipboard.writeText(command.textContent);
      status.textContent = "命令已复制";
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(command);
      selection.removeAllRanges();
      selection.addRange(range);
      status.textContent = "已选中命令，可使用系统复制快捷键";
    }
  });
});

document.querySelectorAll(".cqm-slider input").forEach((input) => input.addEventListener("input", updateSimulator));
renderPreview(JSON.parse(get("cqm-data").textContent));
updateSimulator();
"""


def _codeblock(command: str) -> str:
    return (
        '<div class="cqm-codebox">'
        f'<pre><code class="cqm-code">{escape(command)}</code></pre>'
        '<button type="button" data-copy>复制命令</button></div>'
    )


def _quickstart(platform: str, interpreter: str, member: str, sync_dir: str, install: str) -> str:
    cli = f"{interpreter} codex_quota_monitor.py"
    collect = f'{cli} collect --member-name "{member}"'
    first_commands = collect + " --stdout"
    if platform == "windows":
        first_commands += f'\n# 第二台 Windows 工作机使用不同的成员名\n{cli} collect --member-name "陈工-Win工作站" --stdout'
    shared = f"--sync-dir {sync_dir}"
    schedule = f'{cli} schedule --platform {platform} --member-name "{member}" {shared} {install}'
    shared_commands = collect + " " + shared + "\n" + schedule
    common = f'{cli} serve --host 0.0.0.0 --port 8765 --member-limit 25 --token "YOUR_SYNC_TOKEN"'
    push_options = '--server-url "http://HOST:8765" --token "YOUR_SYNC_TOKEN"'
    http_commands = f"# 汇总机开启服务\n{common}\n# 在每台设备的另一个终端运行\n{collect} {push_options}"
    summary_file = f"{cli} report {shared} --member-limit 25 --json"
    summary_file += " | Out-File -Encoding utf8 summary.json" if platform == "windows" else " > summary.json"
    shared_report = f"{cli} report --brief --member-limit 25 {shared}\n{cli} dashboard {shared} --member-limit 25 --output dashboard.html\n{summary_file}"
    http_report = (
        "# 浏览器打开 http://HOST:8765/dashboard\n"
        f'{cli} dashboard --api-url "http://HOST:8765/api/summary" --output dashboard.html'
    )
    hidden = "" if platform == "macos" else " hidden"
    return f"""
    <div id="guide-{platform}" role="tabpanel" aria-labelledby="tab-{platform}" tabindex="0"{hidden}>
      <ol class="cqm-steps">
        <li class="cqm-panel cqm-step">
          <h3>1. 单机采集</h3>
          {_codeblock(first_commands)}
          <p>启动 Codex 产生用量后运行，终端会打印设备快照。</p>
        </li>
        <li class="cqm-panel cqm-step">
          <h3>2. 多设备同步</h3>
          <div class="cqm-grid-2">
            <div><h4>共享目录及定时采集</h4>{_codeblock(shared_commands)}
            <p>将 <code class="cqm-code">CodexQuotaSync</code> 改为各设备访问的同一个同步目录。定时配置使用原生任务调度。</p></div>
            <div><h4>HTTP 汇总</h4>{_codeblock(http_commands)}
            <p>把 <code class="cqm-code">HOST</code> 换为可信网络内的汇总机地址，并在服务和采集命令中替换同一个上传令牌。</p></div>
          </div>
        </li>
        <li class="cqm-panel cqm-step">
          <h3>3. 查看报表与看板</h3>
          <div class="cqm-grid-2">
            <div><h4>共享目录模式</h4>{_codeblock(shared_report)}
            <p>在浏览器打开 <code class="cqm-code">dashboard.html</code>。也可用页内文件选择器加载更新后的 <code class="cqm-code">summary.json</code>。</p></div>
            <div><h4>HTTP 模式</h4>{_codeblock(http_report)}
            <p>服务页直接显示当前汇总。配置了 API 的本地看板可以手动刷新。</p></div>
          </div>
        </li>
      </ol>
    </div>"""


def _preview_data(summary: dict) -> dict:
    """Include only the fields the preview visibly uses."""
    fields = ("id", "display_name", "member_name", "quota_points_used", "share_of_used_percent")
    account_fields = ("member_limit_percent", "secondary_used_percent", "residual_quota_points", "residual_share_of_used_percent")
    account = summary.get("account") or {}
    return {
        "is_demo": bool(summary.get("is_demo")),
        "account": {field: account.get(field) for field in account_fields},
        "devices": [
            {field: device.get(field) for field in fields}
            for device in summary.get("devices") or []
        ],
    }


def render_intro_html(sample_summary: dict | None = None) -> str:
    """Render the product introduction with a compact quota preview."""
    sample = build_demo_summary() if sample_summary is None else sample_summary
    posix_dir = '"$HOME/CodexQuotaSync"'
    linux_install = (
        "--write-file\n"
        "(crontab -l 2>/dev/null | grep -Fv -- '# codex-quota-monitor' || true; "
        "cat codex-quota-monitor.cron) | crontab -"
    )
    windows_install = "--write-file\n" r"powershell.exe -NoProfile -File .\codex-quota-monitor.ps1"
    quickstart = "".join((
        _quickstart("macos", "python3", "王工-Mac主力", posix_dir, "--install"),
        _quickstart("linux", "python3", "赵工-Linux工作站", posix_dir, linux_install),
        _quickstart("windows", "py -3", "林工-Win台式机", r'"$env:USERPROFILE\CodexQuotaSync"', windows_install),
    ))
    body = _INTRO_BODY.replace("__QUICKSTART__", quickstart)
    return _html_document(_TITLE, body, _INTRO_CSS, _preview_data(sample), _INTRO_JS)


def write_intro_html(output_path: str | Path, sample_summary: dict | None = None) -> Path:
    """Write the UTF-8 product introduction and return its path."""
    return _write_html(output_path, render_intro_html(sample_summary))
