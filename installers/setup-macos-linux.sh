#!/usr/bin/env bash
set -euo pipefail

label=com.codex.quota.monitor
config_dir="$HOME/.codex-quota-monitor"
config_path="$config_dir/config.json"
repo_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
collector="$repo_dir/codex_quota_monitor.py"
member_name=
server_url=
token=
token_supplied=false
sync_dir=
interval_minutes=15
skip_test=false
dry_run=false
uninstall=false

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

while (($#)); do
    case "$1" in
        --member-name|--server-url|--token|--sync-dir|--interval-minutes)
            (($# >= 2)) || fail "$1 需要一个值。"
            case "$1" in
                --member-name) member_name=$2 ;;
                --server-url) server_url=$2 ;;
                --token) token=$2; token_supplied=true ;;
                --sync-dir) sync_dir=$2 ;;
                --interval-minutes) interval_minutes=$2 ;;
            esac
            shift 2
            ;;
        --skip-test) skip_test=true; shift ;;
        --dry-run) dry_run=true; shift ;;
        --uninstall) uninstall=true; shift ;;
        -h|--help)
            printf '%s\n' '安装 Codex 周额度定时采集' \
                '  --member-name 名称 --server-url URL [--token 令牌] 或 --sync-dir 目录' \
                '  --interval-minutes 分钟 --skip-test --dry-run --uninstall'
            exit 0
            ;;
        *) fail "未知参数 $1。" ;;
    esac
done

system_name=$(uname -s)
case "$system_name" in
    Darwin|Linux) ;;
    *) fail '此安装器支持 macOS 和 Linux。' ;;
esac

read_crontab() {
    local current
    command -v crontab >/dev/null || fail '找不到 crontab，请先安装并启用系统的 cron 服务。'
    if current=$(LC_ALL=C crontab -l 2>&1); then
        printf '%s' "$current"
    elif [[ $current != *'no crontab for '* && $current != *"can't open '"*'No such file or directory'* ]]; then
        fail "读取 crontab 失败（$current）。"
    fi
}

without_collector() {
    awk '!/ # codex-quota-monitor[[:space:]]*$/'
}

if $uninstall; then
    if $dry_run; then
        printf '%s\n' '将移除 Codex 周额度定时采集。'
    elif [[ $system_name == Darwin ]]; then
        launchctl bootout "gui/$(id -u)/$label" >/dev/null 2>&1 || true
        rm -f -- "$HOME/Library/LaunchAgents/$label.plist"
    else
        current=$(read_crontab)
        if [[ -n $current ]]; then
            printf '%s\n' "$current" | without_collector | crontab -
        fi
    fi
    if ! $dry_run; then
        printf '已卸载定时采集，保留本机配置 %s。\n' "$config_path"
    fi
    exit 0
fi

if ! python=$(command -v python3) || ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
    fail '需要 Python 3.9 或更新版本。请通过系统包管理器或 python.org 安装 python3。'
fi
[[ -f $collector ]] || fail '找不到 codex_quota_monitor.py，请在完整项目目录中运行安装器。'

if [[ -z $server_url && -z $sync_dir ]]; then
    [[ -t 0 ]] || fail '请使用 --server-url 或 --sync-dir 指定同步目标。'
    default_name=${member_name:-$(hostname)}
    read -r -p "成员名称（默认 $default_name） " member_name
    member_name=${member_name:-$default_name}
    read -r -p '同步方式 [1] 远程汇总网址（推荐） [2] 共享目录（坚果云 / OneDrive） ' choice
    case "${choice:-1}" in
        1)
            read -r -p '远程汇总网址 ' server_url
            [[ -n $server_url ]] || fail '远程汇总网址不能为空。'
            if ! $token_supplied && [[ -z ${CODEX_QUOTA_TOKEN:-} ]]; then
                read -rs -p '上传令牌（输入隐藏，无令牌可留空） ' token
                printf '\n'
                token_supplied=true
            fi
            ;;
        2)
            read -r -p '共享目录路径 ' sync_dir
            [[ -n $sync_dir ]] || fail '共享目录不能为空。'
            ;;
        *) fail '同步方式须为 1 或 2。' ;;
    esac
    read -r -p "上报间隔（分钟，默认 $interval_minutes） " entered_interval
    interval_minutes=${entered_interval:-$interval_minutes}
fi
member_name=${member_name:-$(hostname)}
[[ $interval_minutes =~ ^[1-9][0-9]*$ ]] || fail '上报间隔须为正整数分钟。'
if [[ -n $server_url ]] && ! $token_supplied; then
    token=${CODEX_QUOTA_TOKEN:-}
fi

umask 077
# Pass credentials over stdin so the config writer has no token argument.
printf '%s\0' "$member_name" "$server_url" "$token" "$sync_dir" | "$python" -c '
import json
import os
from pathlib import Path
import sys
import tempfile

member, url, token, sync, _ = sys.stdin.buffer.read().decode("utf-8").split("\0")
path = Path(sys.argv[1])
path.parent.mkdir(parents=True, exist_ok=True)
config = dict(member_name=member, server_url=url or None, token=token or None,
              sync_dir=str(Path(sync).expanduser().resolve()) if sync else None,
              codex_home=None, pricing=None)
temporary = None
try:
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as stream:
        temporary = Path(stream.name)
        os.fchmod(stream.fileno(), 0o600)
        json.dump(config, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    temporary.replace(path)
finally:
    if temporary is not None:
        temporary.unlink(missing_ok=True)
' "$config_path"

if ! $skip_test && ! $dry_run; then
    if ! "$python" "$collector" collect --config "$config_path"; then
        fail '首次采集失败。请检查同步路径，或核对汇总网址和上传令牌。'
    fi
    printf '%s\n' '首次采集成功。'
fi

if [[ $system_name == Darwin ]]; then
    plist=$("$python" -c '
import plistlib
import sys

label, interval, script, config = sys.argv[1:]
plistlib.dump(dict(Label=label, StartInterval=int(interval) * 60,
                   ProgramArguments=[sys.executable, script, "collect", "--config", config]), sys.stdout.buffer)
' "$label" "$interval_minutes" "$collector" "$config_path")
    if $dry_run; then
        printf '%s\n' "$plist"
    else
        agents="$HOME/Library/LaunchAgents"
        mkdir -p -- "$agents"
        temporary=$(mktemp "$agents/$label.XXXXXX")
        trap 'rm -f -- "$temporary"' EXIT
        printf '%s\n' "$plist" > "$temporary"
        mv -f -- "$temporary" "$agents/$label.plist"
        trap - EXIT
        domain="gui/$(id -u)"
        launchctl bootout "$domain/$label" >/dev/null 2>&1 || true
        launchctl bootstrap "$domain" "$agents/$label.plist"
    fi
else
    cron_line=$("$python" -c '
from pathlib import Path
import sys

interval, script, config = sys.argv[1:]
sys.path.insert(0, str(Path(script).parent))
from codex_quota.scheduler import _posix_cron_line

args = [sys.executable, script, "collect", "--config", config]
if any("\n" in arg or "\r" in arg for arg in args):
    sys.exit("cron 路径不能包含换行。")
print(_posix_cron_line(args, int(interval)), end="")
' "$interval_minutes" "$collector" "$config_path")
    if $dry_run; then
        printf '%s\n' "$cron_line"
    else
        current=$(read_crontab)
        {
            if [[ -n $current ]]; then
                printf '%s\n' "$current" | without_collector
            fi
            printf '%s\n' "$cron_line"
        } | crontab -
    fi
fi

if ! $dry_run; then
    printf '已安装定时采集，每 %s 分钟运行一次。配置 %s。\n' "$interval_minutes" "$config_path"
    if [[ -n $server_url ]]; then
        printf '看板 %s\n' "$server_url"
    fi
fi
