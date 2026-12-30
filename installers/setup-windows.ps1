[CmdletBinding()]
param(
    [string] $MemberName,
    [string] $ServerUrl,
    [string] $Token,
    [string] $SyncDir,
    [ValidateRange(1, 1439)] [int] $IntervalMinutes = 15,
    [switch] $SkipTest,
    [switch] $Uninstall,
    [switch] $RemoveConfig
)

$ErrorActionPreference = 'Stop'
$taskName = 'CodexQuotaMonitor'
$repo = Split-Path -Parent $PSScriptRoot
$collector = Join-Path $repo 'codex_quota_monitor.py'
$configDir = Join-Path $env:USERPROFILE '.codex-quota-monitor'
$configPath = Join-Path $configDir 'config.json'
$wrapperPath = Join-Path $configDir 'run-collector.vbs'
$identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$tokenSupplied = $PSBoundParameters.ContainsKey('Token')

function Find-Python {
    foreach ($name in @('py', 'python', 'python3')) {
        $app = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $app) { continue }
        $launcherArgs = @()
        if ($name -eq 'py') { $launcherArgs = @('-3') }
        try {
            $encoded = & $app.Source @launcherArgs -c 'import base64,sys; sys.exit(1) if sys.version_info < (3, 9) else print(base64.b64encode(sys.executable.encode()).decode())' 2>$null
            if ($LASTEXITCODE -eq 0 -and $encoded) {
                $path = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($encoded))
                if (Test-Path -LiteralPath $path -PathType Leaf) { return $path }
            }
        } catch { continue }
    }
    throw '需要 Python 3.9 或更新版本。请运行 winget install Python.Python.3.12，或从 https://www.python.org/downloads/ 安装。'
}

function Set-PrivateFile([string] $Path) {
    try {
        $acl = [System.Security.AccessControl.FileSecurity]::new()
        $acl.SetAccessRuleProtection($true, $false)
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new($identity.User, 'FullControl', 'Allow')
        $acl.AddAccessRule($rule)
        Set-Acl -LiteralPath $Path -AclObject $acl
    } catch {
        try {
            & icacls.exe $Path /inheritance:r /grant:r ('*{0}:(F)' -f $identity.User.Value) 2>$null | Out-Null
            if ($LASTEXITCODE -ne 0) { Write-Warning '未能收紧配置文件的 NTFS 权限，请检查该文件仅当前用户可访问。' }
        } catch {
            Write-Warning '未能收紧配置文件的 NTFS 权限，请检查该文件仅当前用户可访问。'
        }
    }
}

function Read-UploadToken {
    $secureToken = Read-Host '上传令牌（输入隐藏，无令牌可留空）' -AsSecureString
    $buffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($buffer) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($buffer) }
}

function Write-CollectorConfig {
    New-Item -Path $configDir -ItemType Directory -Force | Out-Null
    $tempPath = Join-Path $configDir ([IO.Path]::GetRandomFileName())
    try {
        New-Item -Path $tempPath -ItemType File | Out-Null
        Set-PrivateFile $tempPath
        $config = [ordered]@{
            member_name = $MemberName
            server_url  = $(if ($ServerUrl) { $ServerUrl })
            token       = $(if ($Token) { $Token })
            sync_dir    = $(if ($SyncDir) { [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($SyncDir)) })
            codex_home  = $null
            pricing     = $null
        }
        [IO.File]::WriteAllText($tempPath, ($config | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
        if (Test-Path -LiteralPath $configPath) {
            [IO.File]::Replace($tempPath, $configPath, [NullString]::Value, $true)
        } else {
            [IO.File]::Move($tempPath, $configPath)
        }
        Set-PrivateFile $configPath
    } finally {
        Remove-Item -LiteralPath $tempPath -Force -ErrorAction SilentlyContinue
    }
}

function Register-CollectorTask([string] $Python) {
    $collectorArgs = '"{0}" collect --config "{1}"' -f $collector, $configPath
    $executable = Join-Path (Split-Path -Parent $Python) 'pythonw.exe'
    $arguments = $collectorArgs
    if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
        # wscript.exe is a GUI host. Run mode 0 hides the Python console.
        $command = '"{0}" {1}' -f $Python, $collectorArgs
        $vbs = 'WScript.Quit CreateObject("WScript.Shell").Run("{0}", 0, True)' -f $command.Replace('"', '""')
        [IO.File]::WriteAllText($wrapperPath, $vbs, [Text.Encoding]::Unicode)
        $executable = Join-Path $env:SystemRoot 'System32\wscript.exe'
        $arguments = '//B //NoLogo "{0}"' -f $wrapperPath
    }
    $start = (Get-Date).AddMinutes(1)
    try {
        $action = New-ScheduledTaskAction -Execute $executable -Argument $arguments -WorkingDirectory $repo
        $trigger = New-ScheduledTaskTrigger -Once -At $start -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes)
        $principal = New-ScheduledTaskPrincipal -UserId $identity.Name -LogonType Interactive -RunLevel Limited
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
        Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    } catch {
        Write-Host '正在通过 schtasks 注册当前用户的定时任务。'
        $taskXml = [xml] @'
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers><TimeTrigger><Repetition><Interval></Interval></Repetition><StartBoundary></StartBoundary><Enabled>true</Enabled></TimeTrigger></Triggers>
  <Principals><Principal id="Member"><UserId></UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable><Hidden>true</Hidden><Enabled>true</Enabled></Settings>
  <Actions Context="Member"><Exec><Command></Command><Arguments></Arguments><WorkingDirectory></WorkingDirectory></Exec></Actions>
</Task>
'@
        $taskXml.Task.Triggers.TimeTrigger.Repetition.Interval = "PT${IntervalMinutes}M"
        $taskXml.Task.Triggers.TimeTrigger.StartBoundary = $start.ToString('yyyy-MM-ddTHH:mm:ss')
        $taskXml.Task.Principals.Principal.UserId = $identity.User.Value
        $taskXml.Task.Actions.Exec.Command = $executable
        $taskXml.Task.Actions.Exec.Arguments = $arguments
        $taskXml.Task.Actions.Exec.WorkingDirectory = $repo
        $xmlPath = Join-Path $configDir ([IO.Path]::GetRandomFileName() + '.xml')
        try {
            $taskXml.Save($xmlPath)
            & schtasks.exe /Create /TN $taskName /XML $xmlPath /F | Out-Null
            if ($LASTEXITCODE -ne 0) { throw '无法注册定时任务，请检查当前用户的任务计划程序权限。' }
        } finally {
            Remove-Item -LiteralPath $xmlPath -Force -ErrorAction SilentlyContinue
        }
    }
}

try {
    if ($Uninstall) {
        if (Get-Command Get-ScheduledTask -ErrorAction SilentlyContinue) {
            $task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
            if ($task) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false }
        } else {
            & schtasks.exe /Delete /TN $taskName /F | Out-Null
            if ($LASTEXITCODE -ne 0) { throw '无法删除定时任务，请检查任务是否存在及当前用户权限。' }
        }
        if ($RemoveConfig) {
            Remove-Item -LiteralPath $configPath, $wrapperPath -Force -ErrorAction SilentlyContinue
        }
        Write-Host '已卸载定时采集。' -ForegroundColor Green
        exit 0
    }

    $python = Find-Python
    if (-not (Test-Path -LiteralPath $collector -PathType Leaf)) { throw '请在完整项目目录中运行安装器，找不到 codex_quota_monitor.py。' }
    if (-not $ServerUrl -and -not $SyncDir) {
        if (-not $MemberName) { $MemberName = Read-Host "成员名称（如 林工-Win台式机，默认 $env:COMPUTERNAME）" }
        $choice = Read-Host '同步方式 [1] 远程汇总网址（默认推荐） [2] 共享目录（坚果云 / OneDrive）'
        switch ($choice) {
            { $_ -eq '1' -or -not $_ } {
                $ServerUrl = Read-Host '远程汇总网址（Cloudflare Workers / HTTP 服务）'
                if (-not $ServerUrl) { throw '远程汇总网址不能为空。' }
                if (-not $tokenSupplied -and -not $env:CODEX_QUOTA_TOKEN) {
                    $Token = Read-UploadToken
                    $tokenSupplied = $true
                }
            }
            '2' {
                $SyncDir = Read-Host '共享目录路径'
                if (-not $SyncDir) { throw '共享目录不能为空。' }
            }
            default { throw '同步方式须为 1 或 2。' }
        }
        if (-not $PSBoundParameters.ContainsKey('IntervalMinutes')) {
            $entered = Read-Host '上报间隔（分钟，默认 15）'
            if ($entered) {
                if (-not [int]::TryParse($entered, [ref] $IntervalMinutes) -or $IntervalMinutes -lt 1 -or $IntervalMinutes -gt 1439) {
                    throw '上报间隔须为 1 至 1439 分钟。'
                }
            }
        }
    }
    if (-not $MemberName) { $MemberName = $env:COMPUTERNAME }
    if ($ServerUrl -and -not $tokenSupplied) { $Token = $env:CODEX_QUOTA_TOKEN }

    Write-CollectorConfig
    if (-not $SkipTest) {
        & $python $collector collect --config $configPath
        if ($LASTEXITCODE -ne 0) { throw '首次采集失败，请检查共享目录，或核对汇总网址和上传令牌。' }
        Write-Host '首次采集成功。' -ForegroundColor Green
    }
    Register-CollectorTask $python
    Write-Host "已安装定时采集，每 $IntervalMinutes 分钟运行一次。" -ForegroundColor Green
    Write-Host "配置文件 $configPath"
    if ($ServerUrl) { Write-Host "25% 红线看板 $ServerUrl" }
    exit 0
} catch {
    Write-Host "安装或卸载失败（$($_.Exception.Message)）" -ForegroundColor Red
    exit 1
}
