# Codex 成员周额度监控

用 Python 3.9 或更新版本读取 Codex 本地会话中的用量指标，生成终端报告和 HTML 看板。支持 macOS、Linux 和 Windows，使用 Python 标准库，直接运行即可。

- 每台设备生成独立快照，共用的帐号额度取当前周中最新的官方读数。跨周快照仍可查看，其成本不计入本周汇总。
- 默认一台设备对应一个成员，每位成员的红线是帐号总周额度的 25%。用到 20% 会预警，达到 25% 会触发红线提醒。周窗口开始满 12 小时后，报告显示按当前节奏推算的周末用量，以及剩余天数内每天可用的额度。
- 多台设备并发运行时，按每台设备的模型及 token 权重成本分摊已监控用量。单台设备独跑且帐号周额度随之上涨时，尝试估算每个百分点对应的权重成本。
- 校准后，官方周额度与监控估计之间的差额显示为未监控残差。差额可能来自网页端、移动端或未采集设备，也会受权重和校准误差影响。
- 默认在本机读取和汇总。快照只记录用量指标及必要的设备、帐号指纹等元数据。

## 快速开始

以下命令在项目目录执行。Windows 可把 `python3` 改为 `py -3`。macOS 和 Linux 也可以用脚本的绝对路径直接执行，例如 `/path/to/codex_quota_monitor.py report`。

### 跨外网多人汇总（推荐）

由管理员部署 Cloudflare Workers + KV 作为公网 HTTPS 汇总服务。小团队可在免费额度内运行。部署完成后，把汇总网址和上传令牌交给成员，成员用下方的一键安装器开始上报。打开汇总网址即可查看 25% 红线看板。[部署指南](cloudflare/DEPLOY.md) · [Workers KV 免费额度](https://developers.cloudflare.com/kv/platform/pricing/)

### 成员端一键安装

1. 将完整项目解压到固定目录，并准备 Python 3.9 或更新版本。
2. Windows 双击 `installers/setup-windows.bat`。macOS 或 Linux 在项目目录运行 `bash installers/setup-macos-linux.sh`。
3. 输入成员名称，选择远程汇总或共享目录，填写对应的信息，确认上报间隔。默认每 15 分钟采集一次。首次采集会在安装时验证同步目标。

远程模式请填写汇总服务的基础 URL，例如 `https://codex-quota.example.workers.dev`。安装脚本会把令牌写入当前用户的 `~/.codex-quota-monitor/config.json`，定时任务只传递配置路径。macOS 和 Linux 的文件权限为 `0600`。Windows 会尝试限制 NTFS 权限至当前用户，并以静默方式运行定时任务。

```sh
bash installers/setup-macos-linux.sh --member-name mac-mini --sync-dir /path/to/shared/quota --interval-minutes 15
bash installers/setup-macos-linux.sh --uninstall
```

```powershell
.\installers\setup-windows.bat -MemberName 林工-Win台式机 -SyncDir C:\Shared\Quota -IntervalMinutes 15
.\installers\setup-windows.bat -Uninstall
```

卸载后保留配置，便于重新安装。Windows 可追加 `-RemoveConfig` 同时删除本机配置。macOS 和 Linux 可用 `--dry-run` 预览生成的任务。预览会写入本机配置文件。

### 单机实测

先在这台设备上使用 Codex 产生会话，再运行以下命令。

```sh
python3 codex_quota_monitor.py report
python3 codex_quota_monitor.py collect --stdout
python3 codex_quota_monitor.py dashboard --output dashboard.html
python3 codex_quota_monitor.py intro --output intro.html
```

在浏览器打开生成的 HTML 文件即可查看。采集会依次使用 `--codex-home`、`CODEX_HOME` 或 `~/.codex` 指定的数据目录。

### 多设备共享目录

在每台设备上运行 `collect`，将 `--sync-dir` 指向同一个共享目录在本机的挂载路径。给每台设备设置唯一且稳定的名称。

```powershell
# 在林工的 Windows 台式机上执行
py -3 codex_quota_monitor.py collect --sync-dir C:\Shared\Quota --member-name 林工-Win台式机
# 在陈工的 Windows 工作站上执行
py -3 codex_quota_monitor.py collect --sync-dir C:\Shared\Quota --member-name 陈工-Win工作站
```

macOS 或 Linux 设备可以加入同一个共享目录。汇总机可生成完整报告、群报和看板。

```sh
python3 codex_quota_monitor.py collect --sync-dir /path/to/shared/quota --member-name mac-mini
python3 codex_quota_monitor.py report --sync-dir /path/to/shared/quota
python3 codex_quota_monitor.py report --sync-dir /path/to/shared/quota --brief
python3 codex_quota_monitor.py dashboard --sync-dir /path/to/shared/quota --output dashboard.html
```

共享目录中的每个 `device_<id>.json` 保存该设备最新发布的快照。`report` 和 `dashboard` 读取该目录中已有的快照。它们在省略 `--sync-dir` 时采集本机数据。`--brief` 的纯文本输出可粘贴到微信、飞书或 Slack，状态按 🔴 达红线、🟠 接近红线、🟡 按当前节奏将触线、🟢 红线内、⚪ 跨周或无数据标记。

### 多设备 HTTP 汇总

在汇总机上监听可供设备访问的地址，为上传设置自选令牌。将示例中的 `monitor-host` 和 `YOUR_TOKEN` 换成实际值。

```sh
python3 codex_quota_monitor.py serve --host 0.0.0.0 --port 8765 --data-dir ./snapshots --token YOUR_TOKEN
```

在每台采集设备上运行以下命令，换成各自的设备名称。

```sh
py -3 codex_quota_monitor.py collect --member-name 陈工-Win工作站 --server-url http://monitor-host:8765 --token YOUR_TOKEN
```

浏览器访问 `http://monitor-host:8765/dashboard` 查看实时看板，访问 `/intro` 查看介绍页。接口 `/api/health` 用于健康检查，`/api/summary` 返回汇总 JSON，`/api/devices` 返回设备列表。默认监听 `127.0.0.1:8765`，适用于本机查看。

## 命令参考

执行 `python3 codex_quota_monitor.py <命令> --help` 查看完整参数。

| 命令 | 用途和常用参数 |
| --- | --- |
| `collect` | `--sync-dir` 写入共享目录，`--server-url` 推送到汇总服务，`--config` 读取采集配置，`--stdout` 输出快照 JSON。可同时写入和推送。未指定目标或标准输出时保存到 `~/.codex-quota-monitor/snapshots`。 |
| `report` | 输出本机或同步目录报告。`--brief` 输出群报，`--json` 输出汇总 JSON，`--stale-hours` 设置快照陈旧阈值，默认 24 小时。 |
| `dashboard` | 用 `--output` 指定 HTML 路径。`--api-url http://monitor-host:8765/api/summary` 让页面从汇总 API 获取数据。 |
| `intro` | 导出介绍页。`--with-live-sample` 将本机或 `--sync-dir` 的汇总嵌入页面。 |
| `serve` | 启动 HTTP 服务，可指定 `--host`、`--port`、`--data-dir` 和上传 `--token`。 |
| `schedule` | 生成定时采集配置。可选择 `--platform`、`--interval-minutes`、`--member-name` 和快照目的地。 |
| `init-pricing` | 使用 `--output` 导出可编辑的默认模型权重 JSON。 |
| `init-members` | 导出 `members.example.json`。可用 `--output members.json` 另存为实际使用的配置。 |

`report`、`dashboard` 和 `serve` 都接受 `--usd-per-percent` 手动设置校准系数，并接受 `--warn-threshold` 和 `--crit-threshold` 调整周额度警报阈值。没有足够的单机校准数据时，按权重成本分摊官方用量，残差显示为未知。

### 通过配置文件传递上传令牌

定时采集可直接使用安装器创建的配置。手动配置时，在只允许当前用户读取的 `config.json` 中填写 `member_name`、`server_url`、`token`、`sync_dir`、`codex_home` 和 `pricing`。可省略未用的字段，也可设为 `null`。旧配置的 `device_name` 仍可读取。

```sh
python3 codex_quota_monitor.py collect --config ~/.codex-quota-monitor/config.json
```

显式 CLI 参数覆盖文件值。令牌依次取 `--token`、配置文件的 `token`、进程环境中的 `CODEX_QUOTA_TOKEN`。交互安装可直接在隐藏提示中输入令牌。手动运行时也可以从安全途径给当前进程注入 `CODEX_QUOTA_TOKEN`，随后运行上面的命令。

### 成员红线与可选配置

`report`、`dashboard` 和 `serve` 都接受 `--member-limit` 来设置默认红线，也接受 `--members-config` 来指定配置文件。`collect`、`report`、`dashboard` 和 `schedule` 接受 `--member-name`，原有 `--device-name` 命令仍可使用。

```sh
python3 codex_quota_monitor.py init-members --output members.json
python3 codex_quota_monitor.py report --sync-dir /path/to/shared/quota --members-config members.json --brief
```

将 `members` 下的示例键换成实际快照的 `device.id`，也可从 `device_<id>.json` 的文件名取得。`display_name` 设置报告中的名称。`limit_percent` 可覆盖单个成员的红线。配置中的 `default_limit_percent` 优先于命令行提供的 `--member-limit`。同一人的多台设备可设置相同的 `group_as`，填写要在报告中显示的成员名称。归组后本周用量相加并共同使用一个额度上限。有多个设备配置了不同的红线时，采用其中最低的红线。

### 每周归档

向共享目录采集或向 HTTP 服务上传时，系统还会把当前周窗口的轻量快照写入 `history/<重置日期>/device_<id>.json`。没有重置日期时使用采集日期。同一设备在同一个归档目录中保留最新快照，周重置后生成新的目录。要回看某周，把 `report --sync-dir` 指向对应归档目录。归档保存用量与模型汇总，省略小时明细和校准采样。

## 定时采集

在要定时采集的设备上生成配置。默认每 15 分钟运行一次。将示例的 `--sync-dir` 换成 `--server-url URL --token TOKEN` 即可改用 HTTP 推送。`--write-file` 可接受文件路径。省略路径时写入下列平台的默认文件名。

| 平台 | 示例与安装方式 |
| --- | --- |
| macOS | `python3 codex_quota_monitor.py schedule --platform macos --sync-dir /path/to/shared/quota --install` 将 `com.codex.quota.monitor.plist` 安装到当前用户的 LaunchAgents 并加载。也可用 `--write-file` 导出配置，再执行输出的 `launchctl` 命令。 |
| Linux | `python3 codex_quota_monitor.py schedule --platform linux --sync-dir /path/to/shared/quota --write-file` 生成 `codex-quota-monitor.cron`。在文件所在目录执行输出的安装命令，将采集任务合并到当前用户的 crontab。 |
| Windows | `py -3 codex_quota_monitor.py schedule --platform windows --sync-dir C:\Shared\Quota --member-name 林工-Win台式机 --write-file` 生成 `codex-quota-monitor.ps1`。在文件所在目录执行输出的 PowerShell 安装命令，注册 `CodexQuotaMonitor` 任务。 |

安装后，使用输出的卸载命令可删除采集任务。若自定义了配置路径，请在安装命令中使用实际的源文件路径。生成文件中的脚本路径是绝对路径，移动项目后需重新生成并安装定时任务。

## 自定义模型权重

```sh
python3 codex_quota_monitor.py init-pricing --output pricing.json
python3 codex_quota_monitor.py collect --pricing pricing.json --sync-dir /path/to/shared/quota
```

权重以每百万 token 的美元值表示，用于比较消耗。调整 JSON 中的 `models`、`prefixes` 和 `default`，可分别配置精确模型、模型前缀和未匹配模型。费率字段为 `input`、`cached_input`、`cache_write_input`、`output`。参与汇总的设备应使用同一份权重表，以便比较权重成本。实际订阅账单以供应商记录为准。

## 隐私边界

- 采集只读本地 Codex 会话文件。快照、报告和看板经过指标提取，跳过提示词、对话正文、命令和工具输出、项目路径、原始主机名、原始帐号标识及 Codex 凭据。设备名支持自定义，宜使用不含个人信息的名称。
- 快照包含设备名称与哈希、帐号指纹（若能取得）、模型、计数、金额权重、采集时间及额度变化。正因为这些数据仍能反映使用情况，共享目录和服务仅供有权查看用量的人访问。
- HTTP 令牌只校验上传。读接口和页面向能访问服务的人开放，HTTP 明文传输也不会加密令牌。仅在可信网络使用，跨网络传输时通过具备访问控制的 HTTPS 反向代理或可信隧道访问。
- 一键安装任务通过用户配置文件读取令牌。手动使用 `schedule --token` 会把令牌写入任务配置和进程参数。带实测数据的 HTML 页面会嵌入汇总结果，分享前请检查其中的元数据。
