"""Generate regular snapshot collection jobs for native schedulers."""

from __future__ import annotations

from pathlib import Path, PureWindowsPath
import platform
import plistlib
import shlex
import subprocess
import sys
import tempfile


_LABEL = "com.codex.quota.monitor"
_CRON_MARKER = "# codex-quota-monitor"
_WINDOWS_TASK = "CodexQuotaMonitor"


def _resolve_platform(platform_name):
    if platform_name == "auto":
        platform_name = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(platform.system())
    if platform_name not in ("macos", "linux", "windows"):
        raise ValueError("定时采集仅支持 macOS、Linux 和 Windows。")
    return platform_name


def _absolute_path(value, platform_name):
    if platform_name == "windows" and PureWindowsPath(value).is_absolute():
        return str(PureWindowsPath(value))
    return str(Path(value).expanduser().resolve())


def _python_command(platform_name, python_executable):
    if python_executable is not None:
        return str(python_executable)
    if platform_name == "windows":
        if platform.system() == "Windows":
            executable = Path(sys.executable)
            windowless = executable.with_name("pythonw.exe")
            return str(windowless if windowless.is_file() else executable)
        return "pythonw.exe"
    return sys.executable or "python3"


def _posix_cron_line(args, interval):
    command = shlex.join(args)
    if 60 % interval == 0 and interval < 60:
        expression = f"*/{interval} * * * *"
    elif interval == 60:
        expression = "0 * * * *"
    else:
        expression = "* * * * *"
        command = f'if [ "$(( $(date +%s) / 60 % {interval} ))" -eq 0 ]; then {command}; fi'
    command = command.replace("%", "\\%")
    return f"{expression} {command} {_CRON_MARKER}\n"


def _ps_string(value):
    return "'" + value.replace("'", "''") + "'"


def generate_schedule_config(
    platform_name: str, script_path: str | Path, sync_dir: str | Path | None = None,
    server_url: str | None = None, token: str | None = None, device_name: str | None = None,
    interval_minutes: int = 15, python_executable: str | None = None,
) -> dict:
    platform_name = _resolve_platform(platform_name)
    if not isinstance(interval_minutes, int) or isinstance(interval_minutes, bool) or interval_minutes <= 0:
        raise ValueError("采集间隔必须是正整数分钟。")
    args = [_python_command(platform_name, python_executable), _absolute_path(script_path, platform_name), "collect"]
    if sync_dir is not None:
        args.extend(["--sync-dir", _absolute_path(sync_dir, platform_name)])
    for option, value in (("--server-url", server_url), ("--token", token), ("--member-name", device_name)):
        if value is not None:
            args.extend([option, value])

    if platform_name == "macos":
        filename = f"{_LABEL}.plist"
        content = plistlib.dumps({
            "Label": _LABEL, "ProgramArguments": args, "StartInterval": interval_minutes * 60,
            "RunAtLoad": True,
        }).decode("utf-8")
        install_commands = [
            'mkdir -p "$HOME/Library/LaunchAgents"',
            f'install -m 600 {filename} "$HOME/Library/LaunchAgents/{filename}"',
            f'launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/{filename}"',
        ]
        uninstall_commands = [
            f'launchctl bootout "gui/$(id -u)/{_LABEL}"',
            f'rm "$HOME/Library/LaunchAgents/{filename}"',
        ]
    elif platform_name == "linux":
        if any("\n" in argument or "\r" in argument for argument in args):
            raise ValueError("cron 参数不能包含换行。")
        filename = "codex-quota-monitor.cron"
        content = _posix_cron_line(args, interval_minutes)
        existing = f"crontab -l 2>/dev/null | grep -Fv -- '{_CRON_MARKER}'"
        install_commands = [f"test -r {filename} && ({existing} || true; cat {filename}) | crontab -"]
        uninstall_commands = [f"({existing} || true) | crontab -"]
    else:
        filename = "codex-quota-monitor.ps1"
        content = (
            "$ErrorActionPreference = 'Stop'\n"
            f"$action = New-ScheduledTaskAction -Execute {_ps_string(args[0])} "
            f"-Argument {_ps_string(subprocess.list2cmdline(args[1:]))}\n"
            "$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) "
            f"-RepetitionInterval (New-TimeSpan -Minutes {interval_minutes})\n"
            f"Register-ScheduledTask -TaskName '{_WINDOWS_TASK}' -Action $action -Trigger $trigger -Force | Out-Null\n"
        )
        install_commands = [f"powershell.exe -NoProfile -File .\\{filename}"]
        uninstall_commands = [f"Unregister-ScheduledTask -TaskName '{_WINDOWS_TASK}' -Confirm:$false"]

    return {
        "platform": platform_name, "filename": filename, "content": content,
        "install_commands": install_commands, "uninstall_commands": uninstall_commands,
    }


def _write_config(content, path, *, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False, mode="w", encoding=encoding) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def install_schedule(
    config: dict, write_file: str | Path | None = None, install: bool = False,
) -> Path | None:
    """Write a generated config and optionally load it as a macOS LaunchAgent."""
    if install and (config["platform"] != "macos" or platform.system() != "Darwin"):
        raise ValueError("--install 仅支持在 macOS 上安装 launchd 配置。")
    output = None
    if write_file is not None:
        # Windows PowerShell 5.1 uses the BOM to recognize a UTF-8 script.
        encoding = "utf-8-sig" if config["platform"] == "windows" else "utf-8"
        output = _write_config(config["content"], Path(write_file).expanduser(), encoding=encoding)
    if install:
        from os import getuid

        domain = f"gui/{getuid()}"
        destination = Path.home() / "Library" / "LaunchAgents" / config["filename"]
        _write_config(config["content"], destination)
        service = f"{domain}/{_LABEL}"
        loaded = subprocess.run(["launchctl", "print", service], capture_output=True).returncode == 0
        if loaded:
            subprocess.run(["launchctl", "bootout", service], check=True)
        subprocess.run(["launchctl", "bootstrap", domain, str(destination)], check=True)
        return destination
    return output
