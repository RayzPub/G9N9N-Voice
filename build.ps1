param(
    [switch]$IncludeDeviceConfig,
    [switch]$Install,
    [switch]$NoAutoStart,
    [switch]$NoLaunch,
    [switch]$KeepBuildCache
)

$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    & $python -m unittest discover -v
    if ($LASTEXITCODE) { throw 'Tests failed' }
    & $python -m PyInstaller --noconfirm G9N9N-Voice.spec
    if ($LASTEXITCODE) { throw 'Packaging failed' }

    $distDir = Join-Path $PSScriptRoot 'dist\G9N9N-Voice'
    Copy-Item -LiteralPath '使用说明.txt' -Destination $distDir -Force
    Copy-Item -LiteralPath 'assets\G9N9N-Voice.ico' -Destination $distDir -Force
    Copy-Item -LiteralPath 'install.ps1' -Destination $distDir -Force
    Copy-Item -LiteralPath 'uninstall.ps1' -Destination $distDir -Force
    if ($IncludeDeviceConfig -and (Test-Path -LiteralPath 'remote.local')) {
        Copy-Item -LiteralPath 'remote.local' -Destination $distDir -Force
    }
    if (-not $KeepBuildCache -and (Test-Path -LiteralPath 'build')) {
        Remove-Item -LiteralPath 'build' -Recurse -Force
    }
    if ($Install) {
        & (Join-Path $PSScriptRoot 'install.ps1') `
            -SourceDir $distDir `
            -IncludeDeviceConfig:$IncludeDeviceConfig `
            -NoAutoStart:$NoAutoStart `
            -NoLaunch:$NoLaunch
    }
} finally {
    Pop-Location
}
