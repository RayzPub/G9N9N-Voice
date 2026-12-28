param(
    [string]$SourceDir,
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\G9N9N-Voice'),
    [switch]$IncludeDeviceConfig,
    [switch]$NoAutoStart,
    [switch]$NoLaunch
)

$ErrorActionPreference = 'Stop'

if (-not $SourceDir) {
    if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'G9N9N-Voice.exe')) {
        $SourceDir = $PSScriptRoot
    } else {
        $SourceDir = Join-Path $PSScriptRoot 'dist\G9N9N-Voice'
    }
}

$sourceExe = Join-Path $SourceDir 'G9N9N-Voice.exe'
$sourceInternal = Join-Path $SourceDir '_internal'
if (-not (Test-Path -LiteralPath $sourceExe) -or -not (Test-Path -LiteralPath $sourceInternal)) {
    throw "未找到打包产物：$SourceDir（请先运行 build.ps1，或在解压后的程序目录中运行 install.ps1）"
}

$resolvedSource = (Resolve-Path -LiteralPath $SourceDir).Path.TrimEnd('\')
$resolvedInstall = [System.IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
$sameDir = $resolvedSource.Equals($resolvedInstall, [System.StringComparison]::OrdinalIgnoreCase)

Get-Process -Name 'G9N9N-Voice' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500

New-Item -ItemType Directory -Path $resolvedInstall -Force | Out-Null

if (-not $sameDir) {
    $dstInternal = Join-Path $resolvedInstall '_internal'
    if (Test-Path -LiteralPath $dstInternal) {
        Remove-Item -LiteralPath $dstInternal -Recurse -Force
    }
    Copy-Item -LiteralPath $sourceInternal -Destination $dstInternal -Recurse -Force
    Copy-Item -LiteralPath $sourceExe -Destination (Join-Path $resolvedInstall 'G9N9N-Voice.exe') -Force

    foreach ($name in @('使用说明.txt', 'G9N9N-Voice.ico', 'uninstall.ps1')) {
        $candidate = Join-Path $resolvedSource $name
        if (-not (Test-Path -LiteralPath $candidate)) {
            $fallback = if ($name -eq 'G9N9N-Voice.ico') {
                Join-Path $PSScriptRoot 'assets\G9N9N-Voice.ico'
            } else {
                Join-Path $PSScriptRoot $name
            }
            if (Test-Path -LiteralPath $fallback) {
                $candidate = $fallback
            }
        }
        if (Test-Path -LiteralPath $candidate) {
            Copy-Item -LiteralPath $candidate -Destination (Join-Path $resolvedInstall $name) -Force
        }
    }

    $dstConfig = Join-Path $resolvedInstall 'remote.local'
    $srcConfig = Join-Path $resolvedSource 'remote.local'
    if (-not (Test-Path -LiteralPath $srcConfig)) {
        $repoConfig = Join-Path $PSScriptRoot 'remote.local'
        if ($IncludeDeviceConfig -and (Test-Path -LiteralPath $repoConfig)) {
            $srcConfig = $repoConfig
        }
    }
    if ((Test-Path -LiteralPath $srcConfig) -and ($IncludeDeviceConfig -or -not (Test-Path -LiteralPath $dstConfig))) {
        Copy-Item -LiteralPath $srcConfig -Destination $dstConfig -Force
    }
}

$installedExe = Join-Path $resolvedInstall 'G9N9N-Voice.exe'
$installedIco = Join-Path $resolvedInstall 'G9N9N-Voice.ico'
$iconTarget = if (Test-Path -LiteralPath $installedIco) { $installedIco } else { $installedExe }

# Start Menu shortcut
$startMenuDir = [Environment]::GetFolderPath('Programs')
$shortcutPath = Join-Path $startMenuDir 'G9N9N-Voice.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $installedExe
$shortcut.WorkingDirectory = $resolvedInstall
$shortcut.IconLocation = "$iconTarget,0"
$shortcut.Description = 'G9N9N-Voice'
$shortcut.Save()

# Login auto-start
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if ($NoAutoStart) {
    Remove-ItemProperty -Path $runKey -Name 'G9N9N-Voice' -ErrorAction SilentlyContinue
} else {
    Set-ItemProperty -Path $runKey -Name 'G9N9N-Voice' -Value "`"$installedExe`""
}

# Installed Apps / Uninstall entry
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\G9N9N-Voice'
New-Item -Path $uninstallKey -Force | Out-Null
$sizeKB = [int][Math]::Ceiling(((Get-ChildItem -LiteralPath $resolvedInstall -Recurse -File | Measure-Object Length -Sum).Sum / 1KB))
$uninstallScript = Join-Path $resolvedInstall 'uninstall.ps1'
Set-ItemProperty -Path $uninstallKey -Name 'DisplayName' -Value 'G9N9N-Voice'
Set-ItemProperty -Path $uninstallKey -Name 'DisplayVersion' -Value '1.0.0'
Set-ItemProperty -Path $uninstallKey -Name 'Publisher' -Value 'RayzPub'
Set-ItemProperty -Path $uninstallKey -Name 'InstallLocation' -Value $resolvedInstall
Set-ItemProperty -Path $uninstallKey -Name 'DisplayIcon' -Value $iconTarget
Set-ItemProperty -Path $uninstallKey -Name 'UninstallString' -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$uninstallScript`""
Set-ItemProperty -Path $uninstallKey -Name 'EstimatedSize' -Value $sizeKB -Type DWord
Set-ItemProperty -Path $uninstallKey -Name 'NoModify' -Value 1 -Type DWord
Set-ItemProperty -Path $uninstallKey -Name 'NoRepair' -Value 1 -Type DWord

Write-Host "已安装 G9N9N-Voice 到: $resolvedInstall"
Write-Host "开始菜单快捷方式: $shortcutPath"
Write-Host "开机自启: $(if ($NoAutoStart) { '已禁用' } else { '已开启' })"

if (-not $NoLaunch) {
    Start-Process -FilePath $installedExe -WorkingDirectory $resolvedInstall
    Write-Host "已启动: $installedExe"
}
