# Cloudflare 部署指南

准备一个 Cloudflare 帐号和一个团队共享口令。以下两种方式任选其一。正式部署时设置 `API_TOKEN` 密文，留空会开放读取和上传接口。

## 方式 A · 纯网页部署

无需安装 Node.js。部署使用项目附带的 [worker.js](worker.js)。

1. 在 Cloudflare 控制台搜索 **Workers KV**，点 **Create namespace**，名称可填 `codex-quota-monitor`。
2. 到 **Workers & Pages → Create application → Hello World example**，将 Worker 命名为 `codex-quota-monitor`，部署示例以创建 Worker。
3. 进入 Worker 的 **Bindings → Add binding → KV namespace**，变量名填 `QUOTA_KV`，选择第 1 步创建的命名空间。
4. 到 **Settings → Variables and Secrets → Add**，类型选 **Secret**，名称填 `API_TOKEN`，值填团队口令，保存并部署配置。
5. 点 **Edit Code**，用 [worker.js](worker.js) 的全文替换示例代码，然后点 **Deploy**。
6. 打开 Worker 地址的 `/api/health`，确认 `auth_enabled` 和 `kv_bound` 都是 `true`。访问同一地址的首页，输入口令即可进入仪表板。

Cloudflare 官方文档 [Workers 网页操作](https://developers.cloudflare.com/kv/get-started/) · [设置密文](https://developers.cloudflare.com/workers/configuration/secrets/)

## 方式 B · Wrangler 命令行

安装 Node.js 后，在项目根目录运行以下命令。

```sh
cd cloudflare
npx wrangler login
npx wrangler kv namespace create QUOTA_KV
```

把返回的命名空间 ID 填入 [wrangler.toml](wrangler.toml) 的 `id`。已有 KV 可直接填写它的 ID。接着在同一目录运行下面两条命令。输入口令时使用 Wrangler 的交互提示。首次设置密文时，如 Wrangler 提示创建同名 Worker，确认创建。

```sh
npx wrangler secret put API_TOKEN
npx wrangler deploy
```

以上步骤可直接部署现有文件。若修改了 `codex_quota/dashboard.py`，先在项目根目录运行 `python3 cloudflare/build_worker.py`，重新生成内嵌页面，再部署。

Cloudflare 官方文档 [创建 KV 命名空间](https://developers.cloudflare.com/workers/wrangler/commands/kv/#kv-namespace-create) · [Wrangler 部署](https://developers.cloudflare.com/workers/get-started/guide/)

## 自定义域名（可选）

如果团队访问 `workers.dev` 不稳定，可在 Worker 的 **Settings → Domains & Routes → Add → Custom Domain** 绑定同一 Cloudflare 帐号中已托管的子域名，例如 `quota.example.com`。Cloudflare 自动配置 DNS 和 HTTPS 证书，无需单独购买证书服务。绑定后将新网址发给成员。 [Cloudflare 自定义域名](https://developers.cloudflare.com/workers/configuration/routing/custom-domains/)

## 成员名字和红线（可选）

在 **Settings → Variables and Secrets** 添加文本变量 `MEMBERS_CONFIG_JSON`，或在 KV 中添加键 `config:members`。环境变量优先。JSON 可参考项目的 [members.example.json](../members.example.json)，其中每个键对应上传快照的 `device.id`。

```json
{
  "default_limit_percent": 25,
  "members": {
    "desktop-win-01": { "display_name": "林工", "limit_percent": 22 },
    "workstation-win": { "group_as": "陈工", "limit_percent": 25 },
    "laptop-mac": { "group_as": "陈工", "limit_percent": 24 }
  }
}
```

相同 `group_as` 的设备合并为一个成员，示例中的陈工红线为 24%。`default_limit_percent` 覆盖 `MEMBER_LIMIT_PERCENT`，两者都未配置时使用 25%。

## 成员接入

让成员运行对应平台的一键配置脚本，输入 Worker 或自定义域名的 HTTPS 首页地址和团队口令。

- Windows 使用 [setup-windows.bat](../installers/setup-windows.bat)。
- macOS 或 Linux 使用 [setup-macos-linux.sh](../installers/setup-macos-linux.sh)，可在项目根目录运行 `bash installers/setup-macos-linux.sh`。

上传后在仪表板中点刷新。Workers KV 跨节点同步可能需要约一分钟。[Workers KV 的一致性](https://developers.cloudflare.com/kv/concepts/how-kv-works/)

通过鉴权后，使用 `GET /api/history` 查看归档日期，`weeks` 按从新到旧排列。带上 `?week=YYYY-MM-DD` 可获取该周的汇总。归档在同一设备、同一周的最近一次上传后保留 90 天。
