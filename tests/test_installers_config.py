"""Collector config precedence and platform installer behavior."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from codex_quota.cli import main


ROOT = Path(__file__).resolve().parent.parent
INSTALLERS = ROOT / "installers"
POSIX_SETUP = INSTALLERS / "setup-macos-linux.sh"
BASH = shutil.which("bash")


class CollectConfigTests(unittest.TestCase):
    def setUp(self):
        self.collector = ModuleType("codex_quota.collector")
        self.collector.collect_local_snapshot = Mock(return_value={"device": {"id": "workstation"}})
        self.collector.push_snapshot_http = Mock(return_value={"ok": True})
        self.collector.write_snapshot = Mock(return_value=Path("device_workstation.json"))
        modules = patch.dict(sys.modules, {"codex_quota.collector": self.collector})
        modules.start()
        self.addCleanup(modules.stop)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = Path(directory.name) / "config.json"

    def _collect(self, config=None, flags=(), env_token=None):
        args = ["collect"]
        if config is not None:
            self.config.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
            args.extend(["--config", str(self.config)])
        with patch.dict(os.environ), redirect_stdout(StringIO()), redirect_stderr(StringIO()) as errors:
            if env_token is None:
                os.environ.pop("CODEX_QUOTA_TOKEN", None)
            else:
                os.environ["CODEX_QUOTA_TOKEN"] = env_token
            result = main([*args, *flags])
        self.assertEqual(result, 0, errors.getvalue())

    def test_loads_config_and_member_name_takes_priority_over_legacy_name(self):
        self._collect({
            "member_name": "林工-Win台式机", "device_name": "legacy", "server_url": "https://team.example",
            "token": "config-test-token", "sync_dir": "shared", "codex_home": "codex", "pricing": "pricing.json",
        }, env_token="environment-test-token")
        self.collector.collect_local_snapshot.assert_called_once_with(
            codex_home=Path("codex"), device_name="林工-Win台式机", pricing_path=Path("pricing.json"),
        )
        self.assertEqual(self.collector.write_snapshot.call_args.args[1], Path("shared"))
        self.assertEqual(self.collector.push_snapshot_http.call_args.args[1], "https://team.example")
        self.assertEqual(self.collector.push_snapshot_http.call_args.kwargs["token"], "config-test-token")

    def test_all_explicit_options_override_config_and_environment(self):
        self._collect({
            "member_name": "configured", "server_url": "https://other.example", "token": "config-test-token",
            "sync_dir": "config-share", "codex_home": "config-codex", "pricing": "config-prices.json",
        }, ("--device-name", "owner", "--server-url", "https://cli.example", "--token", "cli-test-token",
            "--sync-dir", "cli-share", "--codex-home", "cli-codex", "--pricing", "cli-prices.json"),
            env_token="environment-test-token")
        self.collector.collect_local_snapshot.assert_called_once_with(
            codex_home=Path("cli-codex"), device_name="owner", pricing_path=Path("cli-prices.json"),
        )
        self.assertEqual(self.collector.write_snapshot.call_args.args[1], Path("cli-share"))
        self.assertEqual(self.collector.push_snapshot_http.call_args.args[1], "https://cli.example")
        self.assertEqual(self.collector.push_snapshot_http.call_args.kwargs["token"], "cli-test-token")

    def test_null_token_uses_environment_and_legacy_device_name(self):
        self._collect({"member_name": None, "device_name": "legacy", "server_url": "https://team.example",
                       "token": None, "sync_dir": None}, env_token="environment-test-token")
        self.assertEqual(self.collector.collect_local_snapshot.call_args.kwargs["device_name"], "legacy")
        self.assertEqual(self.collector.push_snapshot_http.call_args.kwargs["token"], "environment-test-token")
        self.collector.write_snapshot.assert_not_called()

    def test_environment_fallback_without_config_and_explicit_empty_token(self):
        self._collect(flags=("--server-url", "https://team.example"), env_token="environment-test-token")
        self.assertEqual(self.collector.push_snapshot_http.call_args.kwargs["token"], "environment-test-token")
        self._collect({"server_url": "https://team.example", "token": ""}, env_token="environment-test-token")
        self.assertEqual(self.collector.push_snapshot_http.call_args.kwargs["token"], "")

    def test_invalid_config_is_rejected_before_collection(self):
        for config in ([], {"token": ["do-not-print"]}):
            with self.subTest(config=config):
                self.config.write_text(json.dumps(config), encoding="utf-8")
                with redirect_stderr(StringIO()) as errors:
                    self.assertEqual(main(["collect", "--config", str(self.config)]), 1)
                self.assertNotIn("do-not-print", errors.getvalue())
        self.collector.collect_local_snapshot.assert_not_called()


@unittest.skipUnless(BASH and os.name == "posix", "requires Bash and POSIX file modes")
class PosixInstallerTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.config = self.directory / ".codex-quota-monitor" / "config.json"
        self.mock_bin = self.directory / "bin"
        self.mock_bin.mkdir()
        self.env = dict(os.environ, HOME=str(self.directory), PATH=f"{self.mock_bin}{os.pathsep}{os.environ['PATH']}")
        self.env.pop("CODEX_QUOTA_TOKEN", None)

    def _mock_command(self, name, source):
        path = self.mock_bin / name
        path.write_text(f"#!/bin/sh\n{source}\n", encoding="utf-8")
        path.chmod(0o700)

    def _setup(self, *arguments):
        completed = subprocess.run([BASH, str(POSIX_SETUP), *arguments], cwd=self.directory,
                                   env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed.stdout

    def _assert_config(self, expected):
        raw = self.config.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertIn(expected["member_name"].encode("utf-8"), raw)
        self.assertEqual(json.loads(raw), expected)
        self.assertEqual(stat.S_IMODE(self.config.stat().st_mode), 0o600)

    def test_bash_syntax_and_executable(self):
        subprocess.run([BASH, "-n", str(POSIX_SETUP)], check=True)
        self.assertTrue(os.access(POSIX_SETUP, os.X_OK))

    def test_macos_dry_run_preserves_launchagents_and_keeps_token_out_of_plist(self):
        self._mock_command("uname", "echo Darwin")
        self._mock_command("launchctl", "echo 'unexpected launchctl' >&2; exit 1")
        output = self._setup("--dry-run", "--skip-test", "--member-name", "林工-Win台式机",
                             "--server-url", "https://team.example", "--token", "plist-test-token",
                             "--interval-minutes", "20")
        self._assert_config({"member_name": "林工-Win台式机", "server_url": "https://team.example",
                             "token": "plist-test-token", "sync_dir": None, "codex_home": None, "pricing": None})
        self.assertFalse((self.directory / "Library").exists())
        self.assertNotIn("plist-test-token", output)
        plist = plistlib.loads(output.encode("utf-8"))
        self.assertEqual(plist["Label"], "com.codex.quota.monitor")
        self.assertEqual(plist["StartInterval"], 1200)
        self.assertEqual(plist["ProgramArguments"][1:],
                         [str(ROOT / "codex_quota_monitor.py"), "collect", "--config", str(self.config)])

    def test_linux_dry_run_preserves_cron_and_resolves_relative_shared_directory(self):
        self._mock_command("uname", "echo Linux")
        self._mock_command("crontab", "echo 'unexpected crontab' >&2; exit 1")
        output = self._setup("--dry-run", "--skip-test", "--member-name", "陈工-Win工作站", "--sync-dir", "共享文件夹")
        self._assert_config({"member_name": "陈工-Win工作站", "server_url": None, "token": None,
                             "sync_dir": str((self.directory / "共享文件夹").resolve()), "codex_home": None, "pricing": None})
        prefix, command = output.strip().split("* * * * ", maxsplit=1)
        self.assertEqual(prefix, "*/15 ")
        arguments = shlex.split(command, comments=True)
        self.assertEqual(arguments[1:], [str(ROOT / "codex_quota_monitor.py"), "collect", "--config", str(self.config)])
        self.assertTrue(output.rstrip().endswith("# codex-quota-monitor"))

    def test_linux_install_and_uninstall_only_change_marked_cron_job(self):
        self._mock_command("uname", "echo Linux")
        original = "0 * * * * /usr/bin/true\n"
        crontab = self.directory / "crontab.txt"
        crontab.write_text(original, encoding="utf-8")
        self.env["INSTALLER_TEST_CRONTAB"] = str(crontab)
        self._mock_command("crontab", 'case "$1" in -l) cat "$INSTALLER_TEST_CRONTAB";; -) cat > "$INSTALLER_TEST_CRONTAB";; *) exit 1;; esac')
        for interval in (15, 20):
            self._setup("--skip-test", "--sync-dir", "share", "--interval-minutes", str(interval))
            entries = crontab.read_text(encoding="utf-8")
            self.assertTrue(entries.startswith(original + f"*/{interval} "))
            self.assertEqual(entries.count("# codex-quota-monitor"), 1)
        self._setup("--uninstall")
        self.assertEqual(crontab.read_text(encoding="utf-8"), original)
        self.assertTrue(self.config.is_file())


class WindowsInstallerTests(unittest.TestCase):
    def test_batch_bootstrap_uses_utf8_and_preserves_exit_status(self):
        batch = (INSTALLERS / "setup-windows.bat").read_text(encoding="utf-8")
        self.assertIn("chcp 65001 >nul", batch)
        self.assertIn('powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup-windows.ps1" %*', batch)
        self.assertIn('if "%~1"=="" pause', batch)
        self.assertIn("exit /b %SETUP_RESULT%", batch)

    def test_powershell_structure_and_silent_task_configuration(self):
        path = INSTALLERS / "setup-windows.ps1"
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
        source = path.read_text(encoding="utf-8-sig")
        for marker in ("$Uninstall", "$RemoveConfig", "CodexQuotaMonitor", "config.json", "--config", "pythonw.exe",
                       "wscript.exe", "0, True", "Register-ScheduledTask", "schtasks.exe /Create", "icacls.exe",
                       "-AsSecureString", "UTF8Encoding]::new($false)", "winget install Python.Python.3.12"):
            self.assertIn(marker, source)
        here_strings = re.sub(r"@'\n.*?\n'@", "''", source, flags=re.DOTALL)
        tokens = re.compile(r"#[^\n]*|'(?:''|[^'])*'|\"(?:`.|[^\"`])*\"|[(){}\[\]'\"]")
        stack = []
        close = {")": "(", "}": "{", "]": "["}
        for token in tokens.findall(here_strings):
            if token in ("(", "{", "["):
                stack.append(token)
            elif token in close:
                self.assertTrue(stack and stack.pop() == close[token], source)
            else:
                self.assertNotIn(token, ("'", '"'), "unterminated PowerShell quote")
        self.assertEqual(stack, [])

        powershell = shutil.which("pwsh") or shutil.which("powershell")
        if powershell:
            quoted_path = str(path).replace("'", "''")
            parse = f"$errors = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('{quoted_path}', [ref]$null, [ref]$errors); if ($errors) {{ $errors; exit 1 }}"
            subprocess.run([powershell, "-NoProfile", "-Command", parse], check=True, timeout=15)


if __name__ == "__main__":
    unittest.main()
