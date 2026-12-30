"""Command-line entry points for collection, reporting and local hosting."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

from .aggregator import (
    aggregate_snapshots, archive_snapshot, format_brief_report, format_text_report, load_members_config,
    load_snapshots_from_dir,
)


def _default_data_dir():
    return Path.home() / ".codex-quota-monitor" / "snapshots"


def _json(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


def _number(value):
    try:
        number = float(value)
    except (ValueError, OverflowError):
        raise argparse.ArgumentTypeError("请输入有限数值。") from None
    if not math.isfinite(number):
        raise argparse.ArgumentTypeError("请输入有限数值。")
    return number


def _positive_number(value):
    number = _number(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("请输入正数。")
    return number


def _nonnegative_number(value):
    number = _number(value)
    if number < 0:
        raise argparse.ArgumentTypeError("请输入非负数。")
    return number


def _percentage(value):
    number = _nonnegative_number(value)
    if number > 100:
        raise argparse.ArgumentTypeError("阈值须在 0 至 100 之间。")
    return number


def _source_options(parser, *, device=True):
    parser.add_argument("--codex-home", type=Path, help="Codex 数据目录")
    if device:
        _member_name_option(parser)
        parser.add_argument("--pricing", type=Path, help="自定义模型权重 JSON")
    parser.add_argument("--sync-dir", type=Path, help="设备快照目录")


def _push_options(parser):
    parser.add_argument("--server-url", help="HTTP 汇总服务的基础 URL")
    parser.add_argument("--token", help="HTTP 上传令牌")


def _member_name_option(parser):
    parser.add_argument("--member-name", "--device-name", dest="device_name", help="成员显示名称，每台设备使用唯一名称")


def _member_limit(value):
    number = _percentage(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("成员红线须大于 0%。")
    return number


def _aggregate_options(parser):
    parser.add_argument("--usd-per-percent", type=_positive_number, help="每 1 个周额度百分点对应的权重成本")
    parser.add_argument("--warn-threshold", type=_percentage, default=80.0, help="周额度预警百分比（默认 80）")
    parser.add_argument("--crit-threshold", type=_percentage, default=90.0, help="周额度严重警报百分比（默认 90）")
    parser.add_argument("--member-limit", type=_member_limit, default=25.0, help="成员周额度红线百分比（默认 25）")
    parser.add_argument("--members-config", type=Path, help="可选成员名称、归组及红线配置 JSON")


def _local_snapshot(args):
    from .collector import collect_local_snapshot

    name = getattr(args, "device_name", None)
    snapshot = collect_local_snapshot(
        codex_home=args.codex_home, device_name=name,
        pricing_path=getattr(args, "pricing", None),
    )
    if name and not name.isascii():
        device = snapshot["device"]
        # Different names may reduce to the same ASCII slug in the collector.
        suffix = sha256(name.encode("utf-8")).hexdigest()[:12]
        device["id"] = f"{device['id'][:80]}-{suffix}"
    return snapshot


def _summary(args):
    snapshots = load_snapshots_from_dir(args.sync_dir.expanduser()) if args.sync_dir is not None else [_local_snapshot(args)]
    return aggregate_snapshots(
        snapshots, usd_per_percent=getattr(args, "usd_per_percent", None),
        warn_threshold=getattr(args, "warn_threshold", 80.0), crit_threshold=getattr(args, "crit_threshold", 90.0),
        stale_hours=getattr(args, "stale_hours", 24.0),
        member_limit_percent=getattr(args, "member_limit", 25.0),
        members_config=load_members_config(getattr(args, "members_config", None)),
    )


def _collect_config(args):
    config = {}
    if args.config is not None:
        config = json.loads(args.config.expanduser().read_text(encoding="utf-8-sig"))
        if not isinstance(config, dict):
            raise ValueError("采集配置须为 JSON 对象。")

    for flag, keys in (
        ("device_name", ("member_name", "device_name")), ("server_url", ("server_url",)),
        ("token", ("token",)), ("sync_dir", ("sync_dir",)),
        ("codex_home", ("codex_home",)), ("pricing", ("pricing",)),
    ):
        if getattr(args, flag) is not None:
            continue
        for key in keys:
            value = config.get(key)
            if value is None:
                continue
            if not isinstance(value, str):
                raise ValueError(f"采集配置中的 {key} 须为字符串或 null。")
            if flag in ("sync_dir", "codex_home", "pricing"):
                value = Path(value)
            setattr(args, flag, value)
            break
    if args.token is None:
        args.token = os.environ.get("CODEX_QUOTA_TOKEN")


def _collect(args):
    _collect_config(args)
    from .collector import push_snapshot_http, write_snapshot

    snapshot = _local_snapshot(args)
    directory = args.sync_dir
    if directory is None and not args.server_url and not args.stdout:
        directory = _default_data_dir()
    if args.stdout:
        print(_json(snapshot))
    status = sys.stderr if args.stdout else sys.stdout
    if directory is not None:
        directory = directory.expanduser()
        path = write_snapshot(snapshot, directory)
        if args.sync_dir is not None:
            archive_snapshot(snapshot, directory)
        print(path, file=status)
    if args.server_url:
        receipt = push_snapshot_http(snapshot, args.server_url, token=args.token)
        print(_json(receipt), file=status)


def _report(args):
    summary = _summary(args)
    formatter = _json if args.json else format_brief_report if args.brief else format_text_report
    print(formatter(summary))


def _dashboard(args):
    from .dashboard import write_dashboard_html

    summary = None if args.api_url and args.sync_dir is None and args.codex_home is None else _summary(args)
    print(write_dashboard_html(args.output.expanduser(), summary=summary, api_url=args.api_url))


def _intro(args):
    from .intro import write_intro_html

    summary = _summary(args) if args.with_live_sample else None
    print(write_intro_html(args.output.expanduser(), sample_summary=summary))


def _serve(args):
    from .server import run_server

    run_server(args.host, args.port, args.data_dir.expanduser(), token=args.token,
               usd_per_percent=args.usd_per_percent, warn_threshold=args.warn_threshold,
               crit_threshold=args.crit_threshold, member_limit_percent=args.member_limit,
               members_config_path=args.members_config)


def _schedule(args):
    from .scheduler import generate_schedule_config, install_schedule

    script = Path(__file__).resolve().parent.parent / "codex_quota_monitor.py"
    config = generate_schedule_config(args.platform, script, sync_dir=args.sync_dir, server_url=args.server_url,
                                      token=args.token, device_name=args.device_name, interval_minutes=args.interval_minutes)
    output = config["filename"] if args.write_file == "" else args.write_file
    path = install_schedule(config, write_file=output, install=args.install)
    if path is None:
        print(config["content"], end="")
    else:
        print(path)
    if not args.install:
        print("\n安装命令")
        print("\n".join(config["install_commands"]))
    print("\n卸载命令")
    print("\n".join(config["uninstall_commands"]))


def _init_pricing(args):
    from .pricing import export_default_pricing

    print(export_default_pricing(args.output.expanduser()))


def _init_members(args):
    template = Path(__file__).resolve().parent.parent / "members.example.json"
    output = args.output.expanduser()
    if output.resolve() != template:
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(template, output)
    print(output)


def _parser():
    parser = argparse.ArgumentParser(prog="codex-quota-monitor", description="Codex 多设备周额度占比监控")
    commands = parser.add_subparsers(dest="command", required=True)

    collect = commands.add_parser("collect", help="读取本机 Codex 用量并生成快照")
    _source_options(collect)
    _push_options(collect)
    collect.add_argument("--config", type=Path, help="采集配置 JSON，可在文件中保存名称、同步目标及上传令牌")
    collect.add_argument("--stdout", action="store_true", help="将快照 JSON 输出到标准输出")
    collect.set_defaults(run=_collect)

    report = commands.add_parser("report", help="输出额度报告")
    _source_options(report)
    _aggregate_options(report)
    report.add_argument("--stale-hours", type=_nonnegative_number, default=24.0, help="快照过期小时数（默认 24）")
    report_format = report.add_mutually_exclusive_group()
    report_format.add_argument("--json", action="store_true", help="输出汇总 JSON")
    report_format.add_argument("--brief", action="store_true", help="输出可直接粘贴到群聊的额度简报")
    report.set_defaults(run=_report)

    dashboard = commands.add_parser("dashboard", help="导出 HTML 看板")
    _source_options(dashboard)
    _aggregate_options(dashboard)
    dashboard.add_argument("--output", type=Path, default=Path("dashboard.html"), help="HTML 输出路径")
    dashboard.add_argument("--api-url", help="看板刷新时请求的汇总 API URL")
    dashboard.set_defaults(run=_dashboard)

    intro = commands.add_parser("intro", help="导出功能介绍页")
    _source_options(intro, device=False)
    intro.add_argument("--output", type=Path, default=Path("intro.html"), help="HTML 输出路径")
    intro.add_argument("--with-live-sample", action="store_true", help="使用实际汇总数据作为页面示例")
    intro.set_defaults(run=_intro)

    serve = commands.add_parser("serve", help="启动 HTTP 汇总服务")
    serve.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    serve.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    serve.add_argument("--data-dir", type=Path, default=_default_data_dir(), help="接收与汇总快照的目录")
    serve.add_argument("--token", help="用于校验上传请求的令牌")
    _aggregate_options(serve)
    serve.set_defaults(run=_serve)

    schedule = commands.add_parser("schedule", help="生成原生定时采集配置")
    schedule.add_argument("--platform", choices=("auto", "macos", "linux", "windows"), default="auto")
    schedule.add_argument("--sync-dir", type=Path, help="设备快照目录")
    _push_options(schedule)
    _member_name_option(schedule)
    schedule.add_argument("--interval-minutes", type=int, default=15, help="采集间隔（默认 15 分钟）")
    schedule.add_argument("--write-file", nargs="?", const="", metavar="PATH", help="写入配置文件，可省略文件路径")
    schedule.add_argument("--install", action="store_true", help="安装并加载 macOS LaunchAgent")
    schedule.set_defaults(run=_schedule)

    pricing = commands.add_parser("init-pricing", help="导出默认模型权重 JSON")
    pricing.add_argument("--output", type=Path, default=Path("pricing.json"), help="JSON 输出路径")
    pricing.set_defaults(run=_init_pricing)
    members = commands.add_parser("init-members", help="导出成员红线配置示例")
    members.add_argument("--output", type=Path, default=Path("members.example.json"), help="成员 JSON 输出路径")
    members.set_defaults(run=_init_members)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if hasattr(args, "warn_threshold") and args.warn_threshold > args.crit_threshold:
        parser.error("预警阈值不能高于严重警报阈值。")
    if args.command == "serve" and not 0 <= args.port <= 65535:
        parser.error("端口须在 0 至 65535 之间。")
    try:
        args.run(args)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"{parser.prog} {args.command} 失败（{error}）", file=sys.stderr)
        return 1
    return 0
